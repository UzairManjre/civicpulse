"""CivicPulse API entrypoint."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api.v1.router import api_router
from app.config import settings
from app.db.session import engine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("civicpulse")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    log.info("CivicPulse API starting (profile=%s)", settings.active_domain_profile)
    yield


app = FastAPI(
    title="CivicPulse API",
    version="0.1.0",
    description=(
        "Civic issue platform. Citizen reports cluster into issues, attach to physical "
        "infrastructure nodes, and rank by downstream blast radius."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)

app.mount("/uploads", StaticFiles(directory=settings.upload_dir, check_dir=False), name="uploads")


@app.get("/health", tags=["meta"])
async def health() -> dict:
    """Reports each dependency separately.

    Ollama being down is explicitly *not* an unhealthy API: intake falls back to
    the deterministic rule classifier, which is what keeps the demo alive when
    venue wifi is not.
    """
    db_ok, db_detail = False, None
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            postgis = conn.execute(text("SELECT PostGIS_Version()")).scalar()
            has_vector = conn.execute(
                text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
            ).scalar()
        db_ok = True
        db_detail = {"postgis": postgis, "pgvector": bool(has_vector)}
    except Exception as exc:  # noqa: BLE001 - health must never raise
        db_detail = str(exc)

    ollama_ok, models = False, []
    if settings.ai_enabled:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{settings.ollama_base_url}/api/tags")
                resp.raise_for_status()
                models = [m["name"] for m in resp.json().get("models", [])]
            ollama_ok = True
        except Exception as exc:  # noqa: BLE001
            models = [f"unreachable: {exc}"]

    return {
        "status": "ok" if db_ok else "degraded",
        "database": {"ok": db_ok, "detail": db_detail},
        "ollama": {
            "ok": ollama_ok,
            "enabled": settings.ai_enabled,
            "chat_model": settings.ollama_chat_model,
            "chat_model_present": settings.ollama_chat_model in models,
            "embed_model": settings.ollama_embed_model,
            "embed_model_present": settings.ollama_embed_model in models,
            "classification_mode": "llm" if ollama_ok else "rules (fallback)",
        },
        "domain_profile": settings.active_domain_profile,
    }
