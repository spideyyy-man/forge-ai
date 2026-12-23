"""Application configuration using Pydantic Settings."""

import json
from functools import lru_cache
from typing import Annotated, Dict, List, Optional, Tuple, Union
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


DEFAULT_DEV_SECRET_KEY = "forge-ai-production-super-secret-key-change-in-production-min-32-chars"
_INSECURE_SECRET_MARKERS = (
    "change-in-production",
    "change_in_production",
    "changeme",
    "replace-me",
    "replace_me",
    "dev-secret",
    "default-secret",
)
_PROD_ENVIRONMENTS = {"production", "prod"}
_MIN_PROD_SECRET_LENGTH = 32


# Query params that libpq/psql understand but asyncpg does not accept in the
# DSN. Managed Postgres providers (Neon, Supabase, Render, ...) hand out URLs
# that carry these, so we strip them and translate the SSL intent into
# asyncpg connect_args instead.
_LIBPQ_ONLY_PARAMS = {"sslmode", "channel_binding", "options"}
_SSL_ENABLING_VALUES = {"require", "verify-ca", "verify-full", "prefer", "allow", "true", "1"}


def normalize_db_url(raw: str) -> Tuple[str, Dict[str, object]]:
    """Return an asyncpg-compatible SQLAlchemy URL and its connect_args.

    - Upgrades bare ``postgres://`` / ``postgresql://`` schemes to
      ``postgresql+asyncpg://`` so a provider's plain DSN works unchanged.
    - Drops libpq-only query params (``sslmode``, ``channel_binding``,
      ``options``) that asyncpg rejects, and converts an SSL request into
      ``connect_args={"ssl": True}``.
    - Leaves sqlite and already-qualified (``+driver``) URLs untouched.
    """
    url = (raw or "").strip()
    connect_args: Dict[str, object] = {}
    if not url:
        return url, connect_args

    parts = urlsplit(url)
    scheme = parts.scheme

    # Upgrade bare postgres schemes to the async driver.
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"

    # Only postgres needs the libpq param / SSL handling.
    if scheme.startswith("postgresql"):
        kept: List[Tuple[str, str]] = []
        ssl_required = False
        for key, value in parse_qsl(parts.query, keep_blank_values=True):
            lowered = key.lower()
            if lowered in _LIBPQ_ONLY_PARAMS:
                if value.lower() in _SSL_ENABLING_VALUES:
                    ssl_required = True
                continue
            if lowered == "ssl":
                if value.lower() in _SSL_ENABLING_VALUES:
                    ssl_required = True
                continue
            kept.append((key, value))
        parts = parts._replace(scheme=scheme, query=urlencode(kept))
        url = urlunsplit(parts)
        if ssl_required:
            connect_args["ssl"] = True
    elif scheme != parts.scheme:
        url = urlunsplit(parts._replace(scheme=scheme))

    return url, connect_args


class Settings(BaseSettings):
    """FORGE AI server settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Server settings
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = True
    ENVIRONMENT: str = "development"

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://forge:forge@localhost:5432/forge_ai"

    # Security & Auth
    SECRET_KEY: str = DEFAULT_DEV_SECRET_KEY
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24 hours
    ENCRYPTION_KEY: Optional[str] = None

    # Server-host features (skill install/import/scan by path, host shared memory)
    # affect every user, so hardened deployments must opt in.
    ALLOW_HOST_OPERATIONS: bool = False

    # None = open in development; on hardened servers only the first account can register.
    ALLOW_REGISTRATION: Optional[bool] = None

    # CORS
    CORS_ORIGINS: Annotated[List[str], NoDecode] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]

    # Redis Cache & Message Broker (optional)
    REDIS_URL: Optional[str] = None

    # Explicit opt-in for trusted self-hosted provider endpoints on private networks.
    ALLOW_PRIVATE_PROVIDER_NETWORKS: bool = False

    # Agent / WebSocket Settings
    DEVICE_HEARTBEAT_TIMEOUT_SECONDS: int = 60
    PAIRING_CODE_EXPIRE_MINUTES: int = 15

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str):
            if v.lstrip().startswith("["):
                return json.loads(v)
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, list):
            return v
        return ["*"]

    @property
    def is_production(self) -> bool:
        """True when running in a production environment."""
        return self.ENVIRONMENT.strip().lower() in _PROD_ENVIRONMENTS

    @property
    def requires_strong_secret(self) -> bool:
        """True when insecure default/placeholder secrets must fail startup."""
        return self.is_production or not self.DEBUG

    @property
    def registration_open(self) -> bool:
        if self.ALLOW_REGISTRATION is not None:
            return self.ALLOW_REGISTRATION
        return not self.requires_strong_secret

    @property
    def host_operations_allowed(self) -> bool:
        return self.ALLOW_HOST_OPERATIONS or not self.requires_strong_secret

    def validate_security_settings(self) -> None:
        """Fail safely if production or non-dev startup uses an insecure secret."""
        if not self.requires_strong_secret:
            return
        if "*" in self.CORS_ORIGINS:
            raise ValueError("CORS_ORIGINS must list explicit origins outside development.")
        secret = (self.SECRET_KEY or "").strip()
        lowered = secret.lower()
        if (
            not secret
            or secret == DEFAULT_DEV_SECRET_KEY
            or len(secret) < _MIN_PROD_SECRET_LENGTH
            or any(marker in lowered for marker in _INSECURE_SECRET_MARKERS)
        ):
            raise ValueError(
                "Insecure SECRET_KEY for production/non-development environment. "
                "Set a unique, high-entropy SECRET_KEY of at least 32 characters."
            )

    @model_validator(mode="after")
    def _validate_security_on_init(self) -> "Settings":
        self.validate_security_settings()
        return self

    @property
    def sqlalchemy_url(self) -> str:
        """DATABASE_URL normalized to an asyncpg-compatible SQLAlchemy URL."""
        return normalize_db_url(self.DATABASE_URL)[0]

    @property
    def db_connect_args(self) -> Dict[str, object]:
        """Driver connect_args derived from DATABASE_URL (e.g. SSL for managed Postgres)."""
        return normalize_db_url(self.DATABASE_URL)[1]


@lru_cache()
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()


settings = get_settings()
