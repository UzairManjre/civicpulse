"""The single Ollama seam.

Everything the rest of the app knows about model inference passes through here.
Swapping to a hosted provider later touches this file and nothing else.

Design notes:

* Ollama runs on the *host* because it needs the GPU; the container reaches it
  at host.docker.internal. See docker-compose.yml.
* The chat and embedding models are held resident together via keep_alive.
  Measured on the target card (RTX 3080 10GB) they co-reside comfortably -
  gemma-4-E4B at ~3.0GB plus nomic-embed-text at ~0.32GB - so alternating
  between them costs nothing. Loading a *third* large model would evict one, so
  the 12B stays out of the request path and is used only for offline seeding.
* Every generative call is schema-constrained (see app/ai/schemas.py).
* num_predict must be generous. Constrained decoding spends tokens on JSON
  punctuation and indentation, so a ~350 character object costs ~700 tokens.
  Capping too low truncates mid-string and yields either malformed JSON or an
  empty body - measured, not theorised.
* Failure is *expected*, not exceptional. Callers get `None` and fall back to
  the deterministic path in app/ai/fallback.py. Venue wifi and a cold GPU are
  foreseeable; a demo that dies on either is a lost hackathon.
"""

from __future__ import annotations

import base64
import json
import logging
import time
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.config import settings

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

#: Bumped whenever a prompt changes, and recorded on every ai_result row so a
#: stored output can always be traced to the wording that produced it.
PROMPT_VERSION = "v1"


class OllamaUnavailable(RuntimeError):
    """Raised internally when the model cannot be reached or returns garbage."""


class OllamaClient:
    def __init__(
        self,
        base_url: str | None = None,
        chat_model: str | None = None,
        embed_model: str | None = None,
        timeout: float | None = None,
    ) -> None:
        self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
        self.chat_model = chat_model or settings.ollama_chat_model
        self.embed_model = embed_model or settings.ollama_embed_model
        self.timeout = timeout or settings.ollama_timeout_seconds

    # --- health ----------------------------------------------------------- #

    def available(self) -> bool:
        if not settings.ai_enabled:
            return False
        try:
            with httpx.Client(timeout=5.0) as client:
                client.get(f"{self.base_url}/api/tags").raise_for_status()
            return True
        except Exception:  # noqa: BLE001 - any failure means "use the fallback"
            return False

    def installed_models(self) -> list[str]:
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                return [m["name"] for m in resp.json().get("models", [])]
        except Exception:  # noqa: BLE001
            return []

    # --- structured generation -------------------------------------------- #

    def structured(
        self,
        *,
        schema: type[T],
        system: str,
        prompt: str,
        images: list[str | Path] | None = None,
        temperature: float = 0.1,
        num_ctx: int = 8192,
        num_predict: int = 2048,
    ) -> tuple[T, int]:
        """Generate an instance of `schema`. Returns (result, latency_ms).

        Raises OllamaUnavailable on any failure; callers are expected to catch
        it and use the deterministic path rather than surface an error.
        """
        if not settings.ai_enabled:
            raise OllamaUnavailable("AI_ENABLED=false")

        message: dict = {"role": "user", "content": prompt}
        if images:
            message["images"] = [_encode_image(p) for p in images]

        payload = {
            "model": self.chat_model,
            "messages": [{"role": "system", "content": system}, message],
            "stream": False,
            # Constrained decoding: the sampler can only produce conforming JSON.
            "format": schema.model_json_schema(),
            "keep_alive": settings.ollama_keep_alive,
            "options": {
                "temperature": temperature,
                "num_ctx": num_ctx,
                "num_predict": num_predict,
            },
        }

        started = time.perf_counter()
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(f"{self.base_url}/api/chat", json=payload)
                resp.raise_for_status()
                body = resp.json()
        except Exception as exc:  # noqa: BLE001
            raise OllamaUnavailable(f"Ollama request failed: {exc}") from exc

        latency_ms = int((time.perf_counter() - started) * 1000)
        content = (body.get("message") or {}).get("content", "")

        # done_reason "length" means we hit num_predict and the JSON is cut off.
        # Surface it as its own failure so the log says what actually happened.
        if body.get("done_reason") == "length":
            raise OllamaUnavailable(
                f"Output truncated at num_predict={num_predict} "
                f"({body.get('eval_count')} tokens); raise the cap for this schema"
            )

        try:
            return schema.model_validate_json(content), latency_ms
        except ValidationError as exc:
            # Should be unreachable with constrained decoding, but a malformed
            # response must not take down intake.
            log.warning("Schema violation from %s: %s | raw=%.300s", self.chat_model, exc, content)
            raise OllamaUnavailable("Model returned a non-conforming object") from exc
        except json.JSONDecodeError as exc:
            raise OllamaUnavailable("Model returned invalid JSON") from exc

    # --- embeddings -------------------------------------------------------- #

    def embed(self, text: str) -> list[float] | None:
        """768-dim nomic-embed-text vector, or None if unavailable.

        Feeds near-duplicate *ranking*, not the merge decision itself - see the
        calibration note in app/config.py for why the measured margin is too
        thin to gate on.
        """
        result = self.embed_many([text])
        return result[0] if result else None

    def embed_many(self, texts: list[str]) -> list[list[float]] | None:
        """Batch form - strongly preferred.

        Per-request overhead dominates this model: measured ~2.4s for a single
        warm embed versus ~350ms each when batched. Seeding embeds in batches;
        intake embeds one report off the request path.

        The task prefix matters. nomic-embed-text is trained with prefixes and
        `clustering:` gave the tightest floor on same-problem pairs; omitting it
        compresses the whole range, and `search_document:` inverted the ordering
        on our test set outright.
        """
        prefix = settings.embedding_prefix
        cleaned = [f"{prefix}{t.strip()}" if t.strip() else "" for t in texts]
        if not settings.ai_enabled or not any(cleaned):
            return None
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    f"{self.base_url}/api/embed",
                    json={
                        "model": self.embed_model,
                        "input": cleaned,
                        "keep_alive": settings.ollama_keep_alive,
                    },
                )
                resp.raise_for_status()
                vectors = resp.json().get("embeddings") or []
            return vectors or None
        except Exception as exc:  # noqa: BLE001
            log.warning("Embedding failed, continuing without: %s", exc)
            return None


def _encode_image(path: str | Path) -> str:
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


#: Module-level default. Cheap to construct; holds no connection.
ollama = OllamaClient()
