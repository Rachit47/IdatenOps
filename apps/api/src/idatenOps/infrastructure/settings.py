"""Typed application settings loaded from environment variables.

The module keeps configuration parsing in one place. It does not connect to
MySQL, Ollama, ChromaDB, or any other service when settings are read.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv


_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}
_ALLOWED_APP_ENVS = {"local", "development", "test", "production"}


def _read_bool(name: str, *, default: bool) -> bool:
    """Read a boolean environment value without silently accepting typos."""

    raw_value = os.getenv(name)
    if raw_value is None:
        return default

    normalized = raw_value.strip().lower()
    if normalized in _TRUE_VALUES:
        return True
    if normalized in _FALSE_VALUES:
        return False

    accepted = ", ".join(sorted(_TRUE_VALUES | _FALSE_VALUES))
    raise ValueError(
        f"Environment variable {name} must be one of: {accepted}."
    )


@dataclass(frozen=True, slots=True)
class AppSettings:
    """Small, immutable set of settings needed to create the API runtime."""

    app_env: str
    enable_dev_endpoints: bool
    enable_mcp: bool
    database_url: str | None = field(default=None, repr=False)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_device: str = "cpu"
    chroma_persist_dir: str = ".data/chroma"
    chroma_collection: str = "policy_chunks"
    policy_approved_status: str = "approved"
    policy_chunk_size: int = 512
    policy_chunk_overlap: int = 75
    policy_source_root: str = ".data/policy_sources"
    mcp_server_url: str = "http://127.0.0.1:8000/mcp"
    proposal_ttl_minutes: int = 1440
    mcp_request_timeout_seconds: float = 15.0
    database_connect_timeout_seconds: int = 10
    database_read_timeout_seconds: int = 30
    database_write_timeout_seconds: int = 30
    database_pool_timeout_seconds: int = 10
    agent_workflow_timeout_seconds: float = 600.0
    # Part 1 SaaS security, observability, and AI governance settings
    jwt_secret_key: str | None = field(default=None, repr=False)
    jwt_algorithm: str = "HS256"
    jwt_access_ttl_minutes: int = 30
    jwt_refresh_ttl_days: int = 7
    cors_allowed_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    )
    rate_limit_enabled: bool = True
    rate_limit_requests_per_minute: int = 120
    max_upload_bytes: int = 20 * 1024 * 1024
    log_level: str = "INFO"
    log_json: bool = True
    ai_max_model_calls: int = 8
    ai_max_tool_calls: int = 12
    ai_max_workflow_cost_usd: float = 0.50
    default_autonomy_level: int = 2
    ollama_model: str = "qwen3.5:4b"
    ollama_classification_model: str | None = None
    ollama_reasoning_model: str | None = None

    @property
    def is_production(self) -> bool:
        """Return whether production-only safety rules must apply."""

        return self.app_env == "production"

    def require_jwt_secret(self) -> str:
        """Return a validated signing key, refusing weak or missing keys in production."""
        secret = self.jwt_secret_key
        if secret and len(secret) >= 32:
            return secret
        if self.is_production:
            raise ValueError(
                "IDATENOPS_JWT_SECRET_KEY must be set to at least 32 characters in production."
            )
        if not secret:
            raise ValueError("IDATENOPS_JWT_SECRET_KEY is not configured.")
        raise ValueError("IDATENOPS_JWT_SECRET_KEY must be at least 32 characters.")

    @classmethod
    def from_environment(cls) -> AppSettings:
        """Load settings from the process environment and local ``.env`` file."""

        # Existing process variables take priority over values in .env.
        load_dotenv(override=False)

        app_env = os.getenv("APP_ENV", "local").strip().lower()
        if app_env not in _ALLOWED_APP_ENVS:
            allowed = ", ".join(sorted(_ALLOWED_APP_ENVS))
            raise ValueError(f"APP_ENV must be one of: {allowed}.")

        database_url = (
            os.getenv("IDATENOPS_DATABASE_URL")
            or os.getenv("DATABASE_URL")
        )

        proposal_ttl_minutes = _read_int("IDATENOPS_PROPOSAL_TTL_MINUTES", default=1440)
        if proposal_ttl_minutes < 15 or proposal_ttl_minutes > 10080:
            raise ValueError("IDATENOPS_PROPOSAL_TTL_MINUTES must be between 15 and 10080.")

        chunk_size = _read_int("IDATENOPS_POLICY_CHUNK_SIZE", default=512)
        chunk_overlap = _read_int("IDATENOPS_POLICY_CHUNK_OVERLAP", default=75)
        if chunk_size < 2 or chunk_size > 10000:
            raise ValueError("IDATENOPS_POLICY_CHUNK_SIZE must be between 2 and 10000.")
        if chunk_overlap < 0 or chunk_overlap >= chunk_size:
            raise ValueError(
                "IDATENOPS_POLICY_CHUNK_OVERLAP must be at least 0 and smaller "
                "than IDATENOPS_POLICY_CHUNK_SIZE."
            )

        return cls(
            app_env=app_env,
            enable_dev_endpoints=_read_bool(
                "IDATENOPS_ENABLE_DEV_ENDPOINTS",
                default=True,
            ),
            enable_mcp=_read_bool(
                "IDATENOPS_ENABLE_MCP",
                default=False,
            ),
            database_url=database_url.strip() if database_url else None,
            embedding_model=_read_text(
                "IDATENOPS_EMBEDDING_MODEL",
                default="sentence-transformers/all-MiniLM-L6-v2",
            ),
            embedding_device=_read_text("IDATENOPS_EMBEDDING_DEVICE", default="cpu"),
            chroma_persist_dir=_read_text(
                "IDATENOPS_CHROMA_PERSIST_DIR", default=".data/chroma"
            ),
            chroma_collection=_read_text(
                "IDATENOPS_CHROMA_COLLECTION", default="policy_chunks"
            ),
            policy_approved_status=_read_text(
                "IDATENOPS_POLICY_APPROVED_STATUS", default="approved"
            ),
            policy_chunk_size=chunk_size,
            policy_chunk_overlap=chunk_overlap,
            policy_source_root=_read_text(
                "IDATENOPS_POLICY_SOURCE_ROOT", default=".data/policy_sources"
            ),
            mcp_server_url=_read_text(
                "IDATENOPS_MCP_SERVER_URL", default="http://127.0.0.1:8000/mcp"
            ),
            proposal_ttl_minutes=proposal_ttl_minutes,
            mcp_request_timeout_seconds=_read_float(
                "IDATENOPS_MCP_REQUEST_TIMEOUT_SECONDS", default=15.0,
                minimum=1.0, maximum=120.0,
            ),
            database_connect_timeout_seconds=_read_bounded_int(
                "IDATENOPS_DB_CONNECT_TIMEOUT_SECONDS", default=10,
                minimum=1, maximum=300,
            ),
            database_read_timeout_seconds=_read_bounded_int(
                "IDATENOPS_DB_READ_TIMEOUT_SECONDS", default=30,
                minimum=1, maximum=300,
            ),
            database_write_timeout_seconds=_read_bounded_int(
                "IDATENOPS_DB_WRITE_TIMEOUT_SECONDS", default=30,
                minimum=1, maximum=300,
            ),
            database_pool_timeout_seconds=_read_bounded_int(
                "IDATENOPS_DB_POOL_TIMEOUT_SECONDS", default=10,
                minimum=1, maximum=300,
            ),
            agent_workflow_timeout_seconds=_read_float(
                "IDATENOPS_AGENT_WORKFLOW_TIMEOUT_SECONDS", default=600.0,
                minimum=1.0, maximum=3600.0,
            ),
            jwt_secret_key=(
                os.getenv("IDATENOPS_JWT_SECRET_KEY").strip()
                if os.getenv("IDATENOPS_JWT_SECRET_KEY")
                else None
            ),
            jwt_algorithm=_read_text("IDATENOPS_JWT_ALGORITHM", default="HS256"),
            jwt_access_ttl_minutes=_read_bounded_int(
                "IDATENOPS_JWT_ACCESS_TTL_MINUTES", default=30,
                minimum=5, maximum=1440,
            ),
            jwt_refresh_ttl_days=_read_bounded_int(
                "IDATENOPS_JWT_REFRESH_TTL_DAYS", default=7,
                minimum=1, maximum=90,
            ),
            cors_allowed_origins=_read_csv(
                "IDATENOPS_CORS_ALLOWED_ORIGINS",
                default=("http://localhost:5173", "http://127.0.0.1:5173"),
            ),
            rate_limit_enabled=_read_bool(
                "IDATENOPS_RATE_LIMIT_ENABLED", default=True
            ),
            rate_limit_requests_per_minute=_read_bounded_int(
                "IDATENOPS_RATE_LIMIT_RPM", default=120,
                minimum=10, maximum=10000,
            ),
            max_upload_bytes=_read_bounded_int(
                "IDATENOPS_MAX_UPLOAD_BYTES", default=20 * 1024 * 1024,
                minimum=1024, maximum=50 * 1024 * 1024,
            ),
            log_level=_read_text("IDATENOPS_LOG_LEVEL", default="INFO").upper(),
            log_json=_read_bool("IDATENOPS_LOG_JSON", default=True),
            ai_max_model_calls=_read_bounded_int(
                "IDATENOPS_AI_MAX_MODEL_CALLS", default=8,
                minimum=1, maximum=50,
            ),
            ai_max_tool_calls=_read_bounded_int(
                "IDATENOPS_AI_MAX_TOOL_CALLS", default=12,
                minimum=1, maximum=100,
            ),
            ai_max_workflow_cost_usd=_read_float(
                "IDATENOPS_AI_MAX_WORKFLOW_COST_USD", default=0.50,
                minimum=0.0, maximum=100.0,
            ),
            default_autonomy_level=_read_bounded_int(
                "IDATENOPS_DEFAULT_AUTONOMY_LEVEL", default=2,
                minimum=1, maximum=3,
            ),
            ollama_model=_read_text("OLLAMA_MODEL", default="qwen3.5:4b"),
            ollama_classification_model=(
                os.getenv("OLLAMA_CLASSIFICATION_MODEL").strip()
                if os.getenv("OLLAMA_CLASSIFICATION_MODEL")
                else None
            ),
            ollama_reasoning_model=(
                os.getenv("OLLAMA_REASONING_MODEL").strip()
                if os.getenv("OLLAMA_REASONING_MODEL")
                else None
            ),
        )


def _read_text(name: str, *, default: str) -> str:
    """Read a required non-empty text setting."""

    value = os.getenv(name, default).strip()
    if not value:
        raise ValueError(f"Environment variable {name} must not be empty.")
    return value


def _read_int(name: str, *, default: int) -> int:
    """Read an integer setting and reject malformed values clearly."""

    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    try:
        return int(raw_value.strip())
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be an integer.") from exc


def _read_float(
    name: str, *, default: float, minimum: float, maximum: float
) -> float:
    import math

    raw = os.getenv(name)
    try:
        value = default if raw is None else float(raw.strip())
    except ValueError as exc:
        raise ValueError(f"Environment variable {name} must be numeric.") from exc
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(
            f"Environment variable {name} must be between {minimum} and {maximum}."
        )
    return value


def _read_bounded_int(
    name: str, *, default: int, minimum: int, maximum: int
) -> int:
    value = _read_int(name, default=default)
    if not minimum <= value <= maximum:
        raise ValueError(
            f"Environment variable {name} must be between {minimum} and {maximum}."
        )
    return value


def _read_csv(name: str, *, default: tuple[str, ...]) -> tuple[str, ...]:
    """Read a comma-separated list of non-empty strings."""
    raw = os.getenv(name)
    if raw is None:
        return default
    items = tuple(part.strip() for part in raw.split(",") if part.strip())
    return items


def get_settings() -> AppSettings:
    """Return a fresh settings snapshot for the current process environment."""

    return AppSettings.from_environment()
