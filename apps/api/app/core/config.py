from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded exclusively from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Runtime
    ENVIRONMENT: Literal["development", "staging", "production", "test"] = "development"
    LOG_LEVEL: str = "INFO"
    APP_NAME: str = "STARK INTERFACE API"
    APP_VERSION: str = "0.1.0"

    # API
    API_HOST: str = "0.0.0.0"
    API_PORT: int = 8000
    API_V1_PREFIX: str = "/api/v1"
    CORS_ORIGINS: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )

    # Authentication & Sessions
    SESSION_COOKIE_NAME: str = "stark_session"
    CSRF_COOKIE_NAME: str = "stark_csrf"
    SESSION_TTL_HOURS: int = 168
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = 20
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = 60

    # PostgreSQL (credentials must be supplied via environment)
    DATABASE_URL: str | None = None
    POSTGRES_HOST: str = "postgres"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "stark_interface"
    POSTGRES_USER: str | None = None
    POSTGRES_PASSWORD: str | None = None

    # Redis & Celery
    REDIS_URL: str = "redis://redis:6379/0"
    CELERY_BROKER_URL: str = "redis://redis:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://redis:6379/1"

    # Storage
    STORAGE_BACKEND: Literal["local", "s3"] = "local"
    STORAGE_LOCAL_ROOT: str = "./infrastructure/storage/data"
    STORAGE_S3_BUCKET: str = ""
    STORAGE_S3_ENDPOINT: str = ""
    STORAGE_S3_REGION: str = "us-east-1"
    STORAGE_S3_ACCESS_KEY_ID: str | None = None
    STORAGE_S3_SECRET_ACCESS_KEY: str | None = None

    # Asset Upload & Image Validation Limits
    MAX_UPLOAD_FILE_BYTES: int = 25 * 1024 * 1024
    MIN_IMAGE_DIMENSION: int = 64
    MAX_IMAGE_DIMENSION: int = 16384
    MAX_IMAGE_PIXELS: int = 80_000_000

    # AI Scene Understanding & Provider Configuration
    AI_ENABLED: bool = True
    AI_PROVIDER: Literal[
        "auto", "openai", "groq", "anthropic", "gemini", "ollama", "rule_based", "disabled"
    ] = "auto"
    AI_MODEL: str = ""
    AI_VISION_MODEL: str = ""
    AI_API_KEY: str | None = None
    AI_BASE_URL: str = ""
    OPENAI_API_KEY: str | None = None
    GROQ_API_KEY: str | None = None
    ANTHROPIC_API_KEY: str | None = None
    GEMINI_API_KEY: str | None = None
    OLLAMA_BASE_URL: str = "http://host.docker.internal:11434"
    AI_REQUEST_TIMEOUT_SEC: float = 20.0

    # Phase 7: VGGT, AI Depth & SAM 2 Optional Model Endpoints / Checkpoints
    VGGT_ENABLED: bool = False
    VGGT_MODEL_ID: str = "facebook/VGGT-1B"
    VGGT_ENDPOINT: str | None = None
    AI_RECON_ENDPOINT: str | None = None
    AI_DEPTH_MODEL: str = "depth-anything/Depth-Anything-V2-Small-hf"
    SAM2_ENABLED: bool = False
    SAM2_CHECKPOINT: str | None = None
    SAM2_ENDPOINT: str | None = None

    @computed_field
    @property
    def resolved_database_url(self) -> str:
        if self.DATABASE_URL:
            return self.DATABASE_URL
        if self.POSTGRES_USER and self.POSTGRES_PASSWORD:
            return (
                f"postgresql+psycopg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
                f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
            )
        raise ValueError(
            "Database connection is not configured. Set DATABASE_URL or "
            "POSTGRES_USER and POSTGRES_PASSWORD in the environment."
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
