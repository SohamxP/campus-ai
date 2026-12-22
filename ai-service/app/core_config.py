from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    supabase_url: str
    supabase_anon_key: str
    database_url: str

    gemini_api_key: str = ""
    gemini_free_tier_confirmed: bool = False
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_requests_per_minute: int = Field(default=5, ge=1, le=60)
    gemini_requests_per_day: int = Field(default=60, ge=1, le=1000)
    gemini_user_requests_per_day: int = Field(default=12, ge=1, le=1000)

    # Existing indexes must retain their original embedding model and dimensions.
    openai_api_key: str = ""
    openai_embedding_model: str = "text-embedding-3-small"
    embedding_provider: str = "local"
    embedding_dimensions: int = 384

    enable_reranker: bool = True
    compact_reranking: bool = True
    query_embedding_cache_size: int = Field(default=128, ge=0, le=512)
    query_embedding_cache_ttl: int = Field(default=600, ge=0, le=3600)
    db_pool_enabled: bool = True
    db_pool_max_size: int = Field(default=4, ge=1, le=10)

    ai_max_concurrent: int = Field(default=4, ge=1, le=16)
    ai_max_concurrent_per_user: int = Field(default=1, ge=1, le=4)
    embedding_timeout_seconds: float = Field(default=20.0, ge=5, le=60)

    # Opt-in durable queue, versioning/lifecycle, and DB-layer RLS flags.
    ingestion_mode: str = "in_process"  # "in_process" | "queue"
    lifecycle_enabled: bool = False
    enforce_db_rls: bool = False
    max_in_flight_requests: int = Field(default=32, ge=1, le=256)

    frontend_url: str = "http://localhost:3000"

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
    )


settings = Settings()
