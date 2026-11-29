from functools import lru_cache
from pathlib import Path
from typing import Optional
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(_BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


    APP_ENV: str = "development"
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 4501


    DATABASE_URL: str


    DATABASE_POOL: str = "queue"


    REDIS_URL: str = "redis://localhost:6379"


    # Redis key prefix to isolate environments sharing one Upstash instance.
    # local -> lms_local:, saas -> lms_saas:, appliance -> lms_appliance:
    REDIS_KEY_PREFIX: str = "lms_local:"


    ACCESS_TOKEN_SECRET: str
    REFRESH_TOKEN_SECRET: str
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    JWT_ALGORITHM: str = "HS256"
    COOKIE_SECURE: bool = False
    COOKIE_SAME_SITE: str = "lax"

    # CSRF protection for cookie-authenticated state-changing requests.
    CSRF_TOKEN_NAME: str = "XSRF-TOKEN"
    CSRF_HEADER_NAME: str = "X-XSRF-TOKEN"
    CSRF_COOKIE_NAME: str = "XSRF-TOKEN"


    OTP_EMAIL_ENABLED: bool = True
    ALERT_EMAIL_ENABLED: bool = True
    # Email provider selection: "resend" or "gmail".
    EMAIL_PROVIDER: str = "resend"
    # Master switch for outbound alert email. Disabled until a provider is configured.
    EMAIL_ENABLED: bool = False
    # Deployment mode: "local", "saas", or "appliance". Server-controlled only.
    DEPLOYMENT_MODE: str = "local"
    # Resend HTTPS API configuration (used for all alert email delivery).
    # Obtain the API key from the Resend dashboard; never commit it.
    RESEND_API_KEY: Optional[str] = None
    ALERT_EMAIL_FROM: Optional[str] = None
    ALERT_WEBHOOK_URL: Optional[str] = None
    # Gmail OAuth configuration (used when EMAIL_PROVIDER=gmail).
    # Obtain credentials from Google Cloud Console; never commit them.
    GMAIL_CLIENT_ID: Optional[str] = None
    GMAIL_CLIENT_SECRET: Optional[str] = None
    GMAIL_REFRESH_TOKEN: Optional[str] = None
    GMAIL_SENDER_EMAIL: Optional[str] = None
    # Public base URL of the web UI. Alert emails and webhook payloads use it
    # to build absolute links (``{PUBLIC_APP_URL}/alerts/{id}``). Discord, for
    # example, rejects embed URLs that are not absolute.
    PUBLIC_APP_URL: Optional[str] = "http://localhost:5173"


    INGEST_API_USERNAME: str = "log-forwarder"
    INGEST_DEFAULT_TENANT: str = "demoa"
    INGEST_BATCH_MAX_EVENTS: int = 1000
    INGEST_MAX_FILE_BYTES: int = 10_485_760

    # Maximum total request body size for JSON ingestion (/ingest, /ingest/batch,
    # /ingest/ui). Rejected with 413 before expensive parsing.
    INGEST_MAX_BODY_BYTES: int = 1_048_576

    # Maximum size of an individual raw event payload within a batch request.
    INGEST_MAX_RAW_EVENT_BYTES: int = 65_536

    # Syslog-over-HTTPS ingestion limits (SaaS / behind a proxy).
    INGEST_HTTP_SYSLOG_MAX_BYTES: int = 1_048_576
    INGEST_HTTP_SYSLOG_MAX_LINES: int = 1000
    INGEST_RATE_LIMIT: str = "600/minute"
    INGEST_UI_RATE_LIMIT: str = "60/minute"


    SYSLOG_ENABLED: bool = True
    SYSLOG_TENANT: str = "demoa"
    SYSLOG_SOURCE: str = "firewall"
    SYSLOG_USERNAME: str = "syslog"
    SYSLOG_UDP_PORT: int = 5514
    SYSLOG_TCP_PORT: int = 5514

    # Native listener bind address. Use a private interface address (for example
    # 10.0.0.5) to keep port 514 off public interfaces. Compose maps host ports
    # separately via SYSLOG_BIND_IP.
    SYSLOG_BIND_IP: str = "0.0.0.0"
    # Optional comma-separated CIDR allowlist for native syslog sources.
    # Empty means "no source filtering" (rely on firewall rules).
    SYSLOG_ALLOWED_CIDRS: str = ""
    # Bounded retry for transient database failures in the native listener.
    SYSLOG_DB_RETRY_ATTEMPTS: int = 3
    SYSLOG_DB_RETRY_BACKOFF_SECS: float = 0.25
    # Upper bound on concurrent in-flight UDP datagrams.
    SYSLOG_MAX_INFLIGHT: int = 1000
    # Local-only health endpoint used by the container health check.
    INGEST_HEALTH_PORT: int = 8090


    SYSLOG_TIMEZONE: str = "UTC"


    RETENTION_DAYS: int = 7
    RETENTION_SCHEDULE: str = "0 5 * * *"
    RETENTION_INTERVAL_MINUTES: int = 60
    RETENTION_RUN_ON_STARTUP: bool = True


    ALERT_SWEEP_INTERVAL: int = 30
    WORKER_EMBEDDED: bool = False
    SAAS_MODE: bool = False

    # Notification recovery worker interval (seconds).
    NOTIFICATION_RECOVERY_INTERVAL_SECONDS: int = 300


    LOGIN_RATE_LIMIT: str = "5/minute"
    LOGIN_LOCKOUT_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15


    CORS_ORIGINS: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])


    ALLOWED_HOSTS: list[str] = Field(default_factory=lambda: ["localhost", "127.0.0.1", "*.logmanager.local"])

    @field_validator("DATABASE_URL", "REDIS_URL", mode="before")
    @classmethod
    def validate_required_not_empty(cls, v: str) -> str:
        if not v or v.strip() == "":
            raise ValueError("Required environment variable cannot be empty")


        placeholder_patterns = [
            "your_",
            "change_me",
            "dev_",
            "ep-xxxx",
        ]
        for pattern in placeholder_patterns:
            if pattern in v.lower():
                raise ValueError(f"Environment variable appears to contain placeholder: {pattern}")
        return v


    @field_validator("REDIS_KEY_PREFIX", mode="after")
    @classmethod
    def default_redis_prefix(cls, v: str, info) -> str:
        if not v:
            mode = (info.data.get("DEPLOYMENT_MODE") or "local").lower()
            return f"lms_{mode}:"
        return v

    @field_validator("ACCESS_TOKEN_SECRET", "REFRESH_TOKEN_SECRET", mode="before")
    @classmethod
    def validate_auth_secrets(cls, v: str) -> str:
        if not v or v.strip() == "":
            raise ValueError("Auth secret cannot be empty")


        return v

    def cookie_options(self) -> dict:

        secure = self.COOKIE_SECURE or self.APP_ENV == "production"
        same_site = self.COOKIE_SAME_SITE or ("none" if secure else "lax")
        return {
            "httponly": True,
            "secure": secure,
            "samesite": same_site,
            "path": "/",
        }

    def csrf_cookie_options(self) -> dict:
        """Cookie options for the CSRF token (non-HttpOnly so JS can read it)."""

        secure = self.COOKIE_SECURE or self.APP_ENV == "production"
        same_site = self.COOKIE_SAME_SITE or ("none" if secure else "lax")
        return {
            "httponly": False,
            "secure": secure,
            "samesite": same_site,
            "path": "/",
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
