from functools import lru_cache
from pathlib import Path
from typing import List, Literal, Optional
from urllib.parse import urlparse

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_PLACEHOLDER_SECRETS = {
    "",
    "your-super-secret-dev-key",
    "replace_with_32_plus_char_random_secret",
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
    STAGING_ACCESS_TOKEN: str = ""

    # --- Reverse Proxy & Request Limits (EXT-06) ---
    TRUSTED_PROXY_IPS: str = "127.0.0.1,::1"
    TRUST_ALL_PROXIES: bool = False  # Set true ONLY behind managed edge proxy like Railway
    MAX_REQUEST_BODY_BYTES: int = 1_048_576  # 1 MB
    RATE_LIMIT_MAX_BUCKETS: int = 10_000
    PASSWORD_HASH_MAX_CONCURRENCY: int = 4
    EMBEDDING_MAX_CONCURRENCY: int = 2
    CPU_HEAVY_MAX_CONCURRENCY: int = 0  # Optional combined limit for password hashing and embeddings

    # --- Database Configuration ---
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/matchinfluence"
    MIGRATION_DATABASE_URL: Optional[str] = None  # Optional privileged migration role (least-privilege runtime separation)
    DATABASE_SSL_MODE: Optional[Literal["require", "verify-ca", "verify-full", "disable"]] = None
    DATABASE_SSL_ROOT_CERT: Optional[str] = None
    DATABASE_SEARCH_PATH: Optional[str] = "public,extensions"  # Supports Supabase `extensions` schema for pgvector
    DATABASE_STATEMENT_CACHE_SIZE: Optional[int] = None  # Set to 0 for PgBouncer/Supavisor transaction pooling
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_RECYCLE_SECONDS: int = 300
    DB_POOL_TIMEOUT_SECONDS: float = 30.0
    DB_CONNECT_TIMEOUT_SECONDS: float = 60.0
    DB_COMMAND_TIMEOUT_SECONDS: Optional[float] = None
    AUTO_CREATE_LOCAL_DB: bool = False

    # --- Vector Store & Embeddings ---
    VECTOR_BACKEND: Literal["chroma", "pgvector"] = "chroma"
    CHROMA_DB_PATH: str = "./chroma_data"
    EMBEDDING_BACKEND: Literal["torch", "onnx"] = "torch"
    EMBEDDING_MODEL_NAME: str = "all-MiniLM-L6-v2"
    EMBEDDING_MODEL_REVISION: str = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
    EMBEDDING_DIM: int = 384
    ONNX_MODEL_DIR: str = "./model_artifacts/all-MiniLM-L6-v2-onnx"
    ONNX_MODEL_FILENAME: str = "model_fp32.onnx"
    ONNX_INTRA_OP_THREADS: int = 1
    ONNX_INTER_OP_THREADS: int = 1
    ONNX_VERIFY_CHECKSUM: bool = True
    ONNX_ENABLE_CPU_MEM_ARENA: bool = True

    # --- Matching Intelligence V2 Feature Flags (CP-11C / CP-15X) ---
    MATCHING_ALGORITHM: Literal[
        "cp11_default",
        "dense_qualified",
        "dense_lexical_boost",
        "weighted_rrf",
        "weighted_rrf_mmr",
        "adaptive_qualified",
        "fts_dense_rrf",
    ] = "cp11_default"
    MATCHING_RRF_DENSE_WEIGHT: float = 0.70
    MATCHING_RRF_LEXICAL_WEIGHT: float = 0.30

    # --- Authentication & Sessions (EXT-03 / EXT-04) ---
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    REMEMBER_ME_EXPIRE_DAYS: int = 30
    SESSION_IDLE_TIMEOUT_MINUTES: int = 1440  # 24 hours idle expiry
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

    # --- Google reCAPTCHA v3 (EXT-02) ---
    RECAPTCHA_ENABLED: bool = False
    ALLOW_RECAPTCHA_DISABLED_IN_PROD: bool = False
    RECAPTCHA_SITE_KEY: str = ""
    RECAPTCHA_SECRET_KEY: str = ""
    RECAPTCHA_VERIFY_URL: str = "https://www.google.com/recaptcha/api/siteverify"
    RECAPTCHA_MIN_SCORE: float = 0.5
    RECAPTCHA_ALLOWED_HOSTNAMES: str = ""
    RECAPTCHA_MAX_AGE_SECONDS: int = 120

    # --- Google OIDC (EXT-05) ---
    GOOGLE_OAUTH_ENABLED: bool = False
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/auth/oauth/google/callback"

    # --- Microsoft Entra ID OIDC (EXT-05) ---
    MICROSOFT_OAUTH_ENABLED: bool = False
    MICROSOFT_CLIENT_ID: str = ""
    MICROSOFT_CLIENT_SECRET: str = ""
    MICROSOFT_TENANT_ID: str = "common"  # common | organizations | consumers | <tenant-guid>
    MICROSOFT_ALLOWED_TENANT_IDS: str = ""
    MICROSOFT_REDIRECT_URI: str = "http://localhost:8000/auth/oauth/microsoft/callback"
    ALLOW_VERIFIED_EMAIL_AUTO_LINK: bool = False

    # --- Transactional Email (EXT-07 / CP4-05 / CP-15S) ---
    EMAIL_TRANSPORT: str = "smtp"  # smtp | https_api
    EMAIL_API_PROVIDER: Literal["auto", "resend", "postmark", "brevo", "sendgrid"] = "auto"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "no-reply@matchinfluence.local"
    SMTP_USE_TLS: bool = True
    EMAIL_API_URL: str = ""  # Optional HTTPS transactional API endpoint (e.g., Resend/Postmark)
    EMAIL_API_KEY: str = ""
    EMAIL_MAX_RETRIES: int = 2

    # --- AI & LLM Services ---
    LLM_PROVIDER: Literal["disabled", "gemini"] = "disabled"
    LLM_MODEL_NAME: str = "gemini-3.5-flash-lite"
    LLM_MATCH_EXPLANATIONS_ENABLED: bool = False
    LLM_MAX_CONCURRENCY: int = 3
    LLM_TIMEOUT_SECONDS: float = 15.0

    # --- Scraper & Background Ingestion Controls (EXT-08) ---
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
    INGESTION_JOB_DEADLINE_SECONDS: int = 300

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("DATABASE_SSL_MODE", mode="before")
    @classmethod
    def normalize_database_ssl_mode(cls, value: str | None) -> str | None:
        return (value.strip().lower() or None) if value is not None else None

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls,
        init_settings,
        env_settings,
        dotenv_settings,
        file_secret_settings,
    ):
        return init_settings, env_settings, dotenv_settings, file_secret_settings

    @field_validator("DATABASE_URL", "MIGRATION_DATABASE_URL", mode="after")
    @classmethod
    def normalize_database_url(cls, v: str | None) -> str | None:
        if v is None:
            return None
        if v.startswith("postgres://"):
            return v.replace("postgres://", "postgresql+asyncpg://", 1)
        if v.startswith("postgresql://"):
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

    @property
    def trusted_proxy_ips_set(self) -> set[str]:
        return {ip.strip() for ip in self.TRUSTED_PROXY_IPS.split(",") if ip.strip()}

    @property
    def recaptcha_allowed_hostnames_list(self) -> List[str]:
        if self.RECAPTCHA_ALLOWED_HOSTNAMES.strip():
            return [h.strip().lower() for h in self.RECAPTCHA_ALLOWED_HOSTNAMES.split(",") if h.strip()]
        parsed = urlparse(self.FRONTEND_URL)
        if parsed.hostname:
            return [parsed.hostname.lower()]
        return []

    def get_effective_jwt_secret(self) -> str:
        if self.JWT_SECRET_KEY and self.JWT_SECRET_KEY not in _PLACEHOLDER_SECRETS:
            return self.JWT_SECRET_KEY
        if self.is_production:
            raise RuntimeError(
                "JWT_SECRET_KEY must be set to a strong (>=32 char) secret in production/staging."
            )
        return "dev-only-insecure-local-key-do-not-use-in-production-0000"

    def validate_production_startup(self) -> None:
        """Fail fast on missing or insecure configuration in staging or production."""
        if not self.is_production:
            return

        errors: List[str] = []

        # 1. JWT Secret
        if (
            not self.JWT_SECRET_KEY
            or self.JWT_SECRET_KEY in _PLACEHOLDER_SECRETS
            or len(self.JWT_SECRET_KEY) < 32
        ):
            errors.append("JWT_SECRET_KEY must be set and at least 32 characters in production.")

        # 2. Managed PostgreSQL & SQL logging
        if not self.DATABASE_URL or "localhost" in self.DATABASE_URL or "127.0.0.1" in self.DATABASE_URL:
            errors.append("DATABASE_URL must point to a managed PostgreSQL instance in production.")
        if self.DATABASE_SSL_ROOT_CERT and not Path(self.DATABASE_SSL_ROOT_CERT).is_file():
            errors.append(f"DATABASE_SSL_ROOT_CERT file does not exist: {self.DATABASE_SSL_ROOT_CERT}")
        if self.SQL_ECHO:
            errors.append("SQL_ECHO must be False in production.")

        if self.ENVIRONMENT == "staging":
            if len(self.STAGING_ACCESS_TOKEN) < 43 or self.STAGING_ACCESS_TOKEN in {self.JWT_SECRET_KEY, self.INTERNAL_INGEST_API_KEY}:
                errors.append("STAGING_ACCESS_TOKEN must be an independent random token of at least 43 characters.")
            if self.TRUST_ALL_PROXIES:
                errors.append("Staging requires explicit proxy trust.")
            if self.DATABASE_SSL_MODE != "verify-full":
                errors.append("Staging requires DATABASE_SSL_MODE=verify-full.")
            db = urlparse(self.DATABASE_URL)
            if db.scheme != "postgresql+asyncpg" or not db.hostname:
                errors.append("Staging requires an asyncpg PostgreSQL URL.")
            elif db.hostname.endswith(".pooler.supabase.com") and db.port not in {5432, None}:
                errors.append("Staging requires the Supabase session pooler on port 5432.")
            if self.MIGRATION_DATABASE_URL:
                errors.append("Keep MIGRATION_DATABASE_URL outside the staging runtime.")
            if self.VECTOR_BACKEND != "pgvector" or self.EMBEDDING_BACKEND != "onnx" or not self.ONNX_VERIFY_CHECKSUM:
                errors.append("Staging requires pgvector and checksum-verified ONNX artifacts.")
            if self.LLM_PROVIDER != "disabled" or self.ENABLE_BACKGROUND_INGESTION:
                errors.append("Staging requires external inference and background ingestion to be disabled.")

        # 3. Cookies, CSRF, Rate Limiting
        if not self.effective_cookie_secure:
            errors.append("COOKIE_SECURE must be True in production.")
        if not self.CSRF_ENABLED:
            errors.append("CSRF_ENABLED must be True in production.")
        if not self.RATE_LIMIT_ENABLED:
            errors.append("RATE_LIMIT_ENABLED must be True in production.")

        # 4. Email verification & Transactional Email (CP4-05: enforce TLS on SMTP or HTTPS API)
        if not self.REQUIRE_EMAIL_VERIFICATION:
            errors.append("REQUIRE_EMAIL_VERIFICATION must be True in production.")
        transport = (self.EMAIL_TRANSPORT or "smtp").strip().lower()
        if transport == "https_api":
            if not self.EMAIL_API_URL.startswith("https://") or not self.EMAIL_API_KEY:
                errors.append("EMAIL_API_URL (https://) and EMAIL_API_KEY are required when EMAIL_TRANSPORT=https_api.")
        else:
            if not self.SMTP_HOST:
                errors.append("SMTP_HOST must be configured in production.")
            if not self.SMTP_USE_TLS:
                errors.append("SMTP_USE_TLS must be True in production.")
        if not self.SMTP_FROM_EMAIL or self.SMTP_FROM_EMAIL.endswith((".local", "@example.com")):
            errors.append("SMTP_FROM_EMAIL must use a verified production sender domain.")

        # 5. Trusted Public Origin & CORS
        fe = urlparse(self.FRONTEND_URL)
        if fe.scheme != "https" or fe.hostname in {None, "localhost", "127.0.0.1"}:
            errors.append("FRONTEND_URL must be an HTTPS public origin in production.")
        origins = self.allowed_origins_list
        if not origins or any("*" in o or "localhost" in o or "127.0.0.1" in o or not o.startswith("https://") for o in origins):
            errors.append("ALLOWED_ORIGINS must list explicit HTTPS public origins in production.")

        # 6. reCAPTCHA policy
        if self.RECAPTCHA_ENABLED:
            if not self.RECAPTCHA_SECRET_KEY or not self.RECAPTCHA_SITE_KEY:
                errors.append("RECAPTCHA_SITE_KEY and RECAPTCHA_SECRET_KEY are required when RECAPTCHA_ENABLED=true.")
        elif self.ENVIRONMENT == "staging" or not self.ALLOW_RECAPTCHA_DISABLED_IN_PROD:
            errors.append("RECAPTCHA_ENABLED must be True in production unless explicitly overridden.")

        # 7. Explicit OAuth enablement & HTTPS callback validation
        if self.GOOGLE_OAUTH_ENABLED:
            if not self.GOOGLE_CLIENT_ID or not self.GOOGLE_CLIENT_SECRET:
                errors.append("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are required when GOOGLE_OAUTH_ENABLED=true.")
            if not self.GOOGLE_REDIRECT_URI.startswith("https://"):
                errors.append("GOOGLE_REDIRECT_URI must use HTTPS in production.")
        if self.MICROSOFT_OAUTH_ENABLED:
            if not self.MICROSOFT_CLIENT_ID or not self.MICROSOFT_CLIENT_SECRET:
                errors.append("MICROSOFT_CLIENT_ID and MICROSOFT_CLIENT_SECRET are required when MICROSOFT_OAUTH_ENABLED=true.")
            if not self.MICROSOFT_REDIRECT_URI.startswith("https://"):
                errors.append("MICROSOFT_REDIRECT_URI must use HTTPS in production.")

        if errors:
            raise RuntimeError("Production configuration validation failed: " + "; ".join(errors))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
