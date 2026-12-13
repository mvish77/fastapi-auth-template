from typing import Any
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or .env file."""

    # Environment: 'development' or 'production'
    ENV: str = "development"

    # --- Core Database ---
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/your_database_name"

    # --- JWT Authentication ---
    JWT_SECRET_KEY: str = "CHANGE-THIS-TO-SECURE-RANDOM-256-BIT-KEY-IN-PRODUCTION"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours (1440 minutes) - Good UX for low-risk apps
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 30  # 30 days - Allows "stay logged in" for a month

    # --- CSRF Protection ---
    CSRF_SECRET_KEY: str = "CHANGE-THIS-TO-SECURE-RANDOM-KEY-IN-PRODUCTION"
    CSRF_TOKEN_EXPIRE_MINUTES: int = 60

    # --- Google OAuth ---
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None

    # --- Resend Email Service ---
    RESEND_API_KEY: str | None = None
    EMAIL_FROM: str = "My App <noreply@your_domain.com>"
    APP_NAME: str = "My App"
    APP_URL: str = "https://your_domain.com"  # Your frontend URL

    
    # --- CORS ---
    CORS_ALLOWED_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
    ]

    # OTP Limit configuration
    OTP_EXPIRY_MINUTES: int = 10

    # Default domain for cookies
    MY_DOMAIN: str = "localhost"

    # --- Redis (for rate limiting and caching) ---
    REDIS_URL: str = "redis://localhost:6379/0"

    @field_validator("CORS_ALLOWED_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: Any) -> list[str]:
        """Parse CORS_ALLOWED_ORIGINS from comma-separated string or JSON array."""
        if isinstance(v, str):
            # Split comma-separated string and strip whitespace
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        elif isinstance(v, list):
            # Already a list (from JSON or direct assignment)
            return v
        return []

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
