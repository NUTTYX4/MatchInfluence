from functools import lru_cache
from typing import List, Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_PLACEHOLDER_SECRETS = {
    "",
    "your-super-secret-dev-key",
    "change-me",
    "changeme",
    "secret",
    "replace-me",
}


class Settings(BaseSettings):
    # --- Runtime Environment ---
    ENVIRONMENT: str = "development"  # development | test | staging | production
    LOG_LEVEL: str = "INFO"
    SQL_ECHO: bool = False
    FRONTEND_URL: str = "http://localhost:5173"
    STATIC_DIST_DIR: str = "frontend-ui/dist"

    # --- Database Configuration ---
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/matchinfluence"
    DATABASE_SSL_MODE: Optional[str] = None  # e.g. "require", "verify-full"
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    AUTO_CREATE_LOCAL_DB: bool = False

    # --- Vector Store & Embeddings ---
    CHROMA_DB_PATH: str = "./chroma_data"
    EMBEDDING_MODEL_NAME: str = "all-MiniLM-L6-v2"
    EMBEDDING_DIM: int = 384

    # --- Authentication & Sessions ---
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    REMEMBER_ME_EXPIRE_DAYS: int = 30
    PASSWORD_RESET_EXPIRE_MINUTES: int = 15
    EMAIL_VERIFICATION_EXPIRE_HOURS: int = 24
    REQUIRE_EMAIL_VERIFICATION: bool = False
    COOKIE_SECURE: Optional[bool] = None
    COOKIE_SAMESITE: str = "lax"  # lax | strict | none
    COOKIE_DOMAIN: Optional[str] = None
    CSRF_ENABLED: bool = True
    RATE_LIMIT_ENABLED: bool = True

    # --- CORS ---
    ALLOWED_ORIGINS: str = (
        "http://localhost:5173,http://localhost:3000,"
        "http://127.0.0.1:5173,http://127.0.0.1:3000"
    )

    # --- Service-to-Service / Admin Ingestion ---
    INTERNAL_INGEST_API_KEY: str = ""

    # --- reCAPTCHA ---
    RECAPTCHA_ENABLED: bool = False
    RECAPTCHA_SECRET_KEY: str = ""
    RECAPTCHA_VERIFY_URL: str = "https://www.google.com/recaptcha/api/siteverify"
    RECAPTCHA_MIN_SCORE: float = 0.5

    # --- Google OIDC ---
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/auth/oauth/google/callback"

    # --- Microsoft Entra ID OIDC ---
    MICROSOFT_CLIENT_ID: str = ""
    MICROSOFT_CLIENT_SECRET: str = ""
    MICROSOFT_TENANT_ID: str = "common"  # common | organizations | consumers | <tenant-guid>
    MICROSOFT_ALLOWED_TENANT_IDS: str = ""
    MICROSOFT_REDIRECT_URI: str = "http://localhost:8000/auth/oauth/microsoft/callback"

    # --- Transactional Email (SMTP) ---
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "no-reply@matchinfluence.local"
    SMTP_USE_TLS: bool = True

    # --- AI & LLM Services ---
    LLM_BASE_URL: str = "https://models.github.ai/inference"
    LLM_MODEL_NAME: str = "gpt-4o-mini"
    LLM_API_KEY: str = ""
    LLM_MAX_CONCURRENCY: int = 3
    LLM_TIMEOUT_SECONDS: float = 15.0

    # --- Scraper & Background Ingestion Controls ---
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.1-flash-lite"
    YOUTUBE_API_KEY: str = ""
    APIFY_TOKEN: str = ""
    APIFY_INSTAGRAM_URL: str = (
        "https://api.apify.com/v2/acts/apify~instagram-profile-scraper/run-sync-get-dataset-items"
    )
    DATA_REFRESH_INTERVAL_DAYS: int = 7
    ENABLE_BACKGROUND_INGESTION: bool = False
    INGESTION_MAX_PROFILES_PER_RUN: int = 10
    INGESTION_DAILY_LIMIT: int = 50
    INGESTION_MONTHLY_LIMIT: int = 500

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls,
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        # Standard 12-factor precedence: explicit init > OS environment > .env > file secrets
        return init_settings, env_settings, dotenv_settings, file_secret_settings

    @field_validator("DATABASE_URL", mode="after")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        if v.startswith("postgres://"):
            return v.replace("postgres://", "postgresql+asyncpg://", 1)
        if v.startswith("postgresql://") and not v.startswith("postgresql+asyncpg://"):
            return v.replace("postgresql://", "postgresql+asyncpg://", 1)
        return v

    @field_validator("ENVIRONMENT", mode="after")
    @classmethod
    def normalize_environment(cls, v: str) -> str:
        val = v.strip().lower()
        if val not in {"development", "test", "staging", "production"}:
            raise ValueError(f"Unsupported ENVIRONMENT: {v}")
        return val

    @field_validator("COOKIE_SAMESITE", mode="after")
    @classmethod
    def normalize_samesite(cls, v: str) -> str:
        val = v.strip().lower()
        if val not in {"lax", "strict", "none"}:
            raise ValueError(f"Invalid COOKIE_SAMESITE: {v}")
        return val

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT in {"production", "staging"}

    @property
    def effective_cookie_secure(self) -> bool:
        if self.COOKIE_SECURE is not None:
            return self.COOKIE_SECURE
        return self.is_production

    @property
    def allowed_origins_list(self) -> List[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    @property
    def allowed_microsoft_tenants(self) -> List[str]:
        return [t.strip() for t in self.MICROSOFT_ALLOWED_TENANT_IDS.split(",") if t.strip()]

    def get_effective_jwt_secret(self) -> str:
        if self.JWT_SECRET_KEY and self.JWT_SECRET_KEY not in _PLACEHOLDER_SECRETS:
            return self.JWT_SECRET_KEY
        if self.is_production:
            raise RuntimeError(
                "JWT_SECRET_KEY must be set to a strong (>=32 char) secret in production/staging."
            )
        return "dev-only-insecure-local-key-do-not-use-in-production-0000"

    def validate_production_startup(self) -> None:
        """Fail fast on missing/unsafe configuration in staging or production."""
        if not self.is_production:
            return

        errors: List[str] = []
        if (
            not self.JWT_SECRET_KEY
            or self.JWT_SECRET_KEY in _PLACEHOLDER_SECRETS
            or len(self.JWT_SECRET_KEY) < 32
        ):
            errors.append("JWT_SECRET_KEY must be set and at least 32 characters in production.")

        if not self.DATABASE_URL or "localhost" in self.DATABASE_URL or "127.0.0.1" in self.DATABASE_URL:
            errors.append("DATABASE_URL must point to a managed PostgreSQL instance in production.")

        if self.SQL_ECHO:
            errors.append("SQL_ECHO must be False in production.")

        if self.COOKIE_SAMESITE == "none" and not self.effective_cookie_secure:
            errors.append("COOKIE_SAMESITE=none requires COOKIE_SECURE=true.")

        if self.RECAPTCHA_ENABLED and not self.RECAPTCHA_SECRET_KEY:
            errors.append("RECAPTCHA_SECRET_KEY is required when RECAPTCHA_ENABLED=true in production.")

        if errors:
            raise RuntimeError("Production configuration validation failed: " + "; ".join(errors))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
