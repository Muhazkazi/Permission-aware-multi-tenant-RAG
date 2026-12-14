"""Environment-based application settings."""

from functools import lru_cache
from ipaddress import ip_address
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from pydantic import Field, PositiveInt, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.services.chunking import validate_windows

SUPPORTED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})
MINIMUM_JWT_SECRET_LENGTH = 32


LimitName = Literal[
    "tenant_storage_bytes",
    "tenant_document_limit",
    "tenant_daily_queries",
    "tenant_daily_uploads",
    "tenant_upload_slots",
]


class Settings(BaseSettings):
    """Configuration loaded from environment variables and an optional .env file."""

    app_name: str = "Permission-Aware Multi-Tenant RAG API"
    app_env: str = "development"
    demo_mode: bool = False
    query_retention_days: PositiveInt = 30
    feedback_retention_days: PositiveInt = 90
    operational_log_retention_days: PositiveInt = 30
    audit_retention_days: PositiveInt = 365
    backup_retention_days: PositiveInt = 30
    monitoring_enabled: bool = False
    search_concurrency: int = Field(10, ge=1, le=100)
    alert_recipient: str = "operations@example.test"
    alert_sender: str = "monitor@example.test"
    backup_status_path: Path = Path("/run/backup/status.json")
    backup_max_age_hours: int = Field(26, ge=1)
    acl_max_age_seconds: int = Field(300, ge=1)
    login_alert_threshold: int = Field(12, ge=1)
    monitor_api_url: str = "http://api:8000"
    demo_password_key: SecretStr | None = None
    app_version: str = "0.1.0"
    upload_dir: Path = Path.home() / ".permission-aware-rag" / "uploads"
    max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1, le=32 * 1024 * 1024)
    parser_socket: Path = Path("/run/parser/parse.sock")
    clamav_socket: Path = Path("/run/scanner/clamd.sock")
    global_upload_slots: int = Field(16, ge=1)
    tenant_upload_slots: int = Field(4, ge=1)
    tenant_storage_bytes: int = Field(10 * 1024**3, ge=1)
    tenant_document_limit: int = Field(10000, ge=1)
    tenant_daily_uploads: int = Field(1000, ge=1)
    tenant_daily_queries: int = Field(100000, ge=1)
    quota_overrides: dict[str, dict[LimitName, PositiveInt]] = Field(
        default_factory=dict
    )
    db_capacity_path: Path | None = None
    storage_headroom_bytes: int = Field(256 * 1024**2, ge=1)
    storage_headroom_inodes: int = Field(1024, ge=1)
    chunk_size: int = Field(default=1000, ge=1, le=8192)
    chunk_overlap: int = Field(default=100, ge=0)

    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_collection_name: str = Field(default="rag_chunks_v1", min_length=1)
    embedding_dimension: int = Field(default=384, ge=1, le=4096)
    embedding_provider: Literal["local", "sentence-transformers"] = "local"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    hybrid_search: bool = False

    llm_provider: Literal["local", "openai-compatible"] = "local"
    llm_base_url: str = ""
    llm_api_key: SecretStr | None = None
    llm_model: str = Field(default="", max_length=128)
    llm_timeout_seconds: float = Field(default=15, ge=0.1, le=120)
    llm_retries: int = Field(default=2, ge=0, le=4)
    llm_max_input_tokens: int = Field(default=8192, ge=1, le=131072)
    llm_max_output_tokens: int = Field(default=1024, ge=1, le=8192)

    database_url: str | None = None
    redis_url: str = "redis://127.0.0.1:6379/0"
    public_origin: str = "http://127.0.0.1:8000"
    trusted_proxy_ip: str | None = None
    sso_encryption_key: SecretStr | None = None
    mfa_encryption_key: SecretStr | None = None
    smtp_host: str = "127.0.0.1"
    smtp_port: int = Field(default=1025, ge=1, le=65535)
    invitation_sender: str = "invites@rag.local"
    jwt_secret_key: SecretStr | None = None
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = Field(default=15, ge=1, le=60)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    @model_validator(mode="after")
    def validate_upload_settings(self) -> "Settings":
        if not self.upload_dir.is_absolute():
            raise ValueError("UPLOAD_DIR must be an absolute private directory.")
        validate_windows(self.chunk_size, self.chunk_overlap)
        return self

    @model_validator(mode="after")
    def validate_production_jwt_settings(self) -> "Settings":
        """Require a usable signing configuration when running in production."""

        production = self.app_env.strip().casefold() in {"production", "prod"}
        if production and self.demo_mode:
            raise ValueError("DEMO_MODE cannot be enabled in production.")
        url = urlsplit(self.public_origin)
        if (
            not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
            or url.path
            or not (
                url.scheme == "https"
                or (
                    url.scheme == "http"
                    and url.hostname in {"localhost", "127.0.0.1", "::1"}
                )
            )
        ):
            raise ValueError(
                "PUBLIC_ORIGIN must be an HTTPS origin or local loopback origin."
            )
        if self.trusted_proxy_ip:
            ip_address(self.trusted_proxy_ip)
        if self.sso_encryption_key:
            Fernet(self.sso_encryption_key.get_secret_value().encode())
        if self.mfa_encryption_key:
            Fernet(self.mfa_encryption_key.get_secret_value().encode())
        if production:
            self.require_jwt_secret()
            if not self.mfa_encryption_key or url.scheme != "https":
                raise ValueError(
                    "Production requires HTTPS PUBLIC_ORIGIN and MFA_ENCRYPTION_KEY."
                )
        return self

    def company_limits(self, tenant_id: str) -> "Settings":
        changes = self.quota_overrides.get(tenant_id)
        return self.model_copy(update=changes) if changes else self

    def require_jwt_secret(self) -> str:
        """Return a validated JWT secret for security-sensitive operations."""

        secret = self.jwt_secret_key.get_secret_value() if self.jwt_secret_key else ""
        if len(secret) < MINIMUM_JWT_SECRET_LENGTH:
            message = "JWT_SECRET_KEY must be at least 32 characters long."
            raise ValueError(message)
        if self.jwt_algorithm not in SUPPORTED_JWT_ALGORITHMS:
            message = "JWT_ALGORITHM must be one of the supported HMAC algorithms."
            raise ValueError(message)
        return secret


@lru_cache
def get_settings() -> Settings:
    """Return one cached settings instance for the running application."""

    return Settings()
