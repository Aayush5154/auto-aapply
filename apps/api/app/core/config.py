"""Application configuration. All values come from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

API_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = API_ROOT.parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(API_ROOT / ".env"), str(PROJECT_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "AutoApply AI"
    app_env: str = "development"
    secret_key: str = "dev-insecure-change-me-please-use-a-real-secret"
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+asyncpg://autoapply:autoapply@localhost:55432/autoapply"

    storage_dir: Path = Field(default=Path("./storage"))
    max_upload_mb: int = 10

    cors_origins: str = "http://localhost:3000"
    cookie_domain: str | None = None
    secure_cookies: bool = False
    access_token_minutes: int = 30
    refresh_token_days: int = 7

    # LLM: gemini | openai_compat | deepseek | groq | openrouter | ollama | none
    llm_provider: str = "none"
    llm_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"
    llm_base_url: str = ""
    llm_fallback_providers: str = ""
    llm_timeout_seconds: int = 45
    llm_max_retries: int = 2

    # Per-provider credentials (used when llm_api_key is blank, and by fallbacks).
    gemini_api_key: str = ""
    openai_api_key: str = ""
    deepseek_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""
    ollama_base_url: str = "http://127.0.0.1:11434"

    job_sources: str = (
        "greenhouse,lever,ashby,remotive,arbeitnow,himalayas,remoteok,jobicy,"
        "workingnomads,weworkremotely,adzuna,jooble,jsearch"
    )
    ingest_concurrency: int = 6
    verify_concurrency: int = 24
    verify_timeout_seconds: int = 4
    allow_fixture_source: bool = False
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    adzuna_country: str = "in"
    jooble_api_key: str = ""
    jooble_location: str = "India"
    jsearch_api_key: str = ""
    jsearch_country: str = "in"
    enable_scheduler: bool = False
    auto_init_db: bool = True

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def source_keys(self) -> list[str]:
        return [s.strip() for s in self.job_sources.split(",") if s.strip()]

    @property
    def storage_path(self) -> Path:
        path = self.storage_dir
        if not path.is_absolute():
            path = (PROJECT_ROOT / path).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
