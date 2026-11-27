from __future__ import annotations
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = ""
    JWT_SECRET: str = "dev-secret-change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720  # 12 hours

    FRONTEND_URL: str = "http://localhost:3000"
    COOKIE_SECURE: bool = False  # Must be True on HTTPS (Render + Vercel)

    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_BUCKET: str = "po_documents"

    ENABLE_OCR: bool = False
    MAX_UPLOAD_BYTES: int = 5 * 1024 * 1024  # 5 MB

    @field_validator("FRONTEND_URL", "SUPABASE_URL", mode="before")
    @classmethod
    def strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/") if isinstance(v, str) else v


settings = Settings()
