"""Boundary-parsed application configuration."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings parsed from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_version: str = "0.1.0"
    database_url: str = Field(
        default="sqlite+pysqlite:///./campus_rag_dev.db",
        alias="DATABASE_URL",
    )
    auth_mode: Literal["mock", "campus_oauth"] = Field(
        default="mock",
        alias="AUTH_MODE",
    )
    campus_uid_hash_salt: str = Field(
        default="dev-only-replace-in-prod",
        min_length=8,
        alias="CAMPUS_UID_HASH_SALT",
    )
    session_ttl_hours: int = Field(default=168, ge=1, le=720, alias="SESSION_TTL_HOURS")
    cookie_secure: bool = Field(default=False, alias="COOKIE_SECURE")
    session_cookie_name: str = "campus_session"
    object_storage_endpoint: str = Field(
        default="http://objects:9000",
        alias="OBJECT_STORAGE_ENDPOINT",
    )
    object_storage_bucket: str = Field(
        default="campus-snapshots",
        alias="OBJECT_STORAGE_BUCKET",
    )
    llm_provider: Literal["mock", "openai_compatible"] = Field(
        default="mock",
        alias="LLM_PROVIDER",
    )
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    embedding_dim: int = Field(default=1536, ge=1, alias="EMBEDDING_DIM")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
