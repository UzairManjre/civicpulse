"""Application settings, loaded from environment / .env."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore"
    )

    # --- Database ---
    database_url: str = "postgresql+psycopg://civicpulse:civicpulse@localhost:5432/civicpulse"

    # --- Ollama ---
    # Ollama runs on the host because it needs the GPU. Every generative task uses
    # one resident chat model; swapping models mid-demo stalls a 10GB card for seconds.
    ollama_base_url: str = "http://host.docker.internal:11434"
    ollama_chat_model: str = "hf.co/unsloth/gemma-4-E4B-it-qat-GGUF:UD-Q4_K_XL"
    ollama_embed_model: str = "nomic-embed-text:latest"
    ollama_timeout_seconds: float = 90.0
    #: Hold both models in VRAM between calls. They co-reside on a 10GB card,
    #: so this removes reload latency without causing eviction.
    ollama_keep_alive: str = "30m"
    # Demo safety switch: false forces the deterministic rule classifier everywhere.
    ai_enabled: bool = True

    # --- Auth ---
    jwt_secret: str = "dev-only-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7

    # --- App ---
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    active_domain_profile: str = "urban_ward"
    public_location_fuzz_metres: int = 25
    upload_dir: str = "var/uploads"

    # --- Domain tuning (see docs/00-ARCHITECTURE-PLAN.md) ---
    # Clustering gate: geography, time and category compatibility. These three
    # are exact and are what actually decide whether two reports merge.
    cluster_radius_metres: int = 120
    cluster_window_hours: int = 72
    # Near-duplicate interception at intake is deliberately tighter than
    # clustering: we only interrupt the citizen when we are confident.
    duplicate_radius_metres: int = 60
    duplicate_window_hours: int = 336  # 14 days - an unfixed pothole stays reportable
    #
    # Embedding similarity is a RANKING signal, never a gate. Measured on
    # nomic-embed-text with the `clustering:` prefix over hand-labelled civic
    # report pairs: genuinely-same problems scored 0.724-0.87 (avg 0.805) while
    # unrelated pairs reached 0.714 (avg 0.667). A ~0.01 margin cannot carry a
    # merge decision, so geography + time + category decide, and similarity only
    # orders the candidates and colours the confidence shown to staff.
    embedding_prefix: str = "clustering: "
    embedding_similarity_strong: float = 0.78
    embedding_similarity_weak: float = 0.70
    # Graph traversal bounds. Both are required for termination on cyclic topology.
    graph_max_hops: int = 4
    graph_min_weight: float = 0.05
    # Recurrence: N resolutions at one node inside M months implies a systemic fault.
    recurrence_count_threshold: int = 3
    recurrence_window_months: int = 6

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
