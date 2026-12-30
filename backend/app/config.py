"""Load configuration without exposing credentials in responses or logs."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: Optional[SecretStr] = None
    database_url: Optional[SecretStr] = None
    test_database_url: Optional[SecretStr] = None
    # Hybrid uses the local Chroma index; keyword is the deterministic fallback/baseline.
    retrieval_mode: Literal["keyword", "hybrid"] = "hybrid"
    chroma_path: str = ".chroma"
    # Short-lived, per-worker model proposal cache. Zero disables caching;
    # upper limits keep private memory bounded even under repeated requests.
    model_cache_ttl_seconds: int = Field(default=300, ge=0, le=3600)
    model_cache_max_entries: int = Field(default=256, ge=0, le=1024)
    model_metrics_endpoint_enabled: bool = True
    # Local monorepo checkout may serve sibling UI; hosted backend is API-only.
    serve_local_frontend: bool = True


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
