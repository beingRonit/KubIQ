"""Environment-backed backend settings."""
from __future__ import annotations

import ipaddress
import json
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

# Optional project-root .env support. Explicit operating-system variables take
# precedence (override=False), so the launcher, CI and one-off shells keep
# working unchanged. python-dotenv is declared in requirements.txt.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - only when the dependency is absent
    pass
else:
    load_dotenv(_PROJECT_ROOT / ".env", override=False)

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_MAX_MESSAGES_DEFAULT = 200
GMAIL_MAX_MESSAGES_LIMIT = 1000

# Phase 10.1 security defaults. Development values are deliberately local-only;
# production requires KUBIQ_CORS_ORIGINS to be set explicitly.
ENVIRONMENTS = ("development", "test", "production")
DEFAULT_CORS_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")
SESSION_TTL_MINUTES_DEFAULT = 720
SESSION_TTL_MINUTES_MAX = 10080
RATE_LIMIT_REQUESTS_DEFAULT = 300
AUTH_RATE_LIMIT_REQUESTS_DEFAULT = 10
RATE_LIMIT_WINDOW_SECONDS_DEFAULT = 60


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_csv(name: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in os.environ.get(name, "").split(",") if part.strip())


def _optional(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = _optional(os.environ.get(name))
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def _validate_origin(origin: str) -> str:
    if origin == "*":
        raise ValueError("KUBIQ_CORS_ORIGINS must list explicit origins, not '*'")
    parts = urlsplit(origin)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError("KUBIQ_CORS_ORIGINS entries must be absolute http(s) origins")
    if parts.path not in {"", "/"} or parts.query or parts.fragment or parts.username or parts.password:
        raise ValueError("KUBIQ_CORS_ORIGINS entries must not contain a path, query, or credentials")
    return f"{parts.scheme}://{parts.netloc}".lower()


def _validate_proxy(value: str) -> str:
    try:
        ipaddress.ip_network(value, strict=False)
    except ValueError as exc:
        raise ValueError("KUBIQ_TRUSTED_PROXIES entries must be IP addresses or CIDR ranges") from exc
    return value


@dataclass(frozen=True)
class Settings:
    database_path: Path
    metrics_path: Path
    admin_token: str | None
    profile_tokens: dict[str, int]
    # Phase 8 Gmail integration. Disabled and unconfigured by default.
    gmail_enabled: bool = False
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str | None = None
    token_encryption_key: str | None = None
    gmail_sender_allowlist: tuple[str, ...] = ()
    gmail_labels: tuple[str, ...] = ()
    gmail_from_date: str | None = None
    gmail_max_messages: int = GMAIL_MAX_MESSAGES_DEFAULT
    gmail_scopes: tuple[str, ...] = (GMAIL_READONLY_SCOPE,)
    # Phase 10.1 authentication and API hardening.
    environment: str = "development"
    session_ttl_seconds: int = SESSION_TTL_MINUTES_DEFAULT * 60
    allow_static_bearer: bool = True
    cors_origins: tuple[str, ...] = DEFAULT_CORS_ORIGINS
    cors_origins_explicit: bool = False
    rate_limit_enabled: bool = True
    rate_limit_requests: int = RATE_LIMIT_REQUESTS_DEFAULT
    auth_rate_limit_requests: int = AUTH_RATE_LIMIT_REQUESTS_DEFAULT
    rate_limit_window_seconds: int = RATE_LIMIT_WINDOW_SECONDS_DEFAULT
    trusted_proxies: tuple[str, ...] = ()

    @property
    def production(self) -> bool:
        return self.environment == "production"

    @property
    def static_bearer_allowed(self) -> bool:
        """Static environment tokens are a development-only bearer shortcut."""
        return self.allow_static_bearer and not self.production


def load_settings() -> Settings:
    root = Path(__file__).resolve().parents[2]
    db_value = os.environ.get("KUBIQ_DB_PATH", str(root / "data" / "databases" / "kubiq.sqlite3"))
    metrics_value = os.environ.get("KUBIQ_METRICS_PATH", str(root / "results" / "metrics.json"))
    raw_tokens = os.environ.get("KUBIQ_PROFILE_TOKENS", "{}")
    try:
        token_map = json.loads(raw_tokens)
    except json.JSONDecodeError as exc:
        raise ValueError("KUBIQ_PROFILE_TOKENS must be a JSON object") from exc
    if not isinstance(token_map, dict) or any(not isinstance(k, str) or not k or not isinstance(v, int) or v <= 0 for k, v in token_map.items()):
        raise ValueError("KUBIQ_PROFILE_TOKENS must map nonempty bearer tokens to positive integer profile IDs")

    max_messages = GMAIL_MAX_MESSAGES_DEFAULT
    raw_max = _optional(os.environ.get("KUBIQ_GMAIL_MAX_MESSAGES"))
    if raw_max is not None:
        try:
            max_messages = int(raw_max)
        except ValueError as exc:
            raise ValueError("KUBIQ_GMAIL_MAX_MESSAGES must be an integer") from exc
        if not 1 <= max_messages <= GMAIL_MAX_MESSAGES_LIMIT:
            raise ValueError(f"KUBIQ_GMAIL_MAX_MESSAGES must be between 1 and {GMAIL_MAX_MESSAGES_LIMIT}")

    from_date = _optional(os.environ.get("KUBIQ_GMAIL_FROM_DATE"))
    if from_date is not None:
        try:
            if date.fromisoformat(from_date).isoformat() != from_date:
                raise ValueError
        except ValueError as exc:
            raise ValueError("KUBIQ_GMAIL_FROM_DATE must use YYYY-MM-DD") from exc

    environment = (os.environ.get("KUBIQ_ENV") or "development").strip().lower()
    if environment not in ENVIRONMENTS:
        raise ValueError("KUBIQ_ENV must be development, test, or production")

    # Long-lived environment tokens stay usable for login in every environment.
    # Direct bearer use is a development/test compatibility path only; production
    # always requires a session token.
    allow_static_bearer = _env_flag("KUBIQ_ALLOW_STATIC_BEARER", default=environment != "production")
    if environment == "production":
        allow_static_bearer = False

    raw_origins = _env_csv("KUBIQ_CORS_ORIGINS")
    cors_origins_explicit = bool(raw_origins)
    cors_origins = tuple(_validate_origin(origin) for origin in raw_origins) if raw_origins else DEFAULT_CORS_ORIGINS

    return Settings(
        Path(db_value),
        Path(metrics_value),
        _optional(os.environ.get("KUBIQ_ADMIN_TOKEN")),
        token_map,
        gmail_enabled=_env_flag("KUBIQ_GMAIL_ENABLED"),
        google_client_id=_optional(os.environ.get("GOOGLE_CLIENT_ID")),
        google_client_secret=_optional(os.environ.get("GOOGLE_CLIENT_SECRET")),
        google_redirect_uri=_optional(os.environ.get("GOOGLE_REDIRECT_URI")),
        token_encryption_key=_optional(os.environ.get("KUBIQ_TOKEN_ENCRYPTION_KEY")),
        gmail_sender_allowlist=tuple(value.casefold() for value in _env_csv("KUBIQ_GMAIL_SENDER_ALLOWLIST")),
        gmail_labels=_env_csv("KUBIQ_GMAIL_LABELS"),
        gmail_from_date=from_date,
        gmail_max_messages=max_messages,
        environment=environment,
        session_ttl_seconds=_int_env(
            "KUBIQ_SESSION_TTL_MINUTES",
            SESSION_TTL_MINUTES_DEFAULT,
            1,
            SESSION_TTL_MINUTES_MAX,
        ) * 60,
        allow_static_bearer=allow_static_bearer,
        cors_origins=cors_origins,
        cors_origins_explicit=cors_origins_explicit,
        rate_limit_enabled=_env_flag("KUBIQ_RATE_LIMIT_ENABLED", default=True),
        rate_limit_requests=_int_env("KUBIQ_RATE_LIMIT_REQUESTS", RATE_LIMIT_REQUESTS_DEFAULT, 1, 100000),
        auth_rate_limit_requests=_int_env("KUBIQ_AUTH_RATE_LIMIT_REQUESTS", AUTH_RATE_LIMIT_REQUESTS_DEFAULT, 1, 10000),
        rate_limit_window_seconds=_int_env("KUBIQ_RATE_LIMIT_WINDOW_SECONDS", RATE_LIMIT_WINDOW_SECONDS_DEFAULT, 1, 3600),
        trusted_proxies=tuple(_validate_proxy(value) for value in _env_csv("KUBIQ_TRUSTED_PROXIES")),
    )


def validate_security_settings(settings: Settings) -> None:
    """Reject unsafe production configuration before the API starts serving."""
    if not settings.production:
        return
    if not settings.cors_origins_explicit:
        raise ValueError("KUBIQ_CORS_ORIGINS must be set explicitly in production")
    if not settings.cors_origins:
        raise ValueError("KUBIQ_CORS_ORIGINS must not be empty in production")
    if not settings.rate_limit_enabled:
        raise ValueError("KUBIQ_RATE_LIMIT_ENABLED must stay enabled in production")
