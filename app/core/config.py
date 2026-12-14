"""Application configuration settings."""

import os
from typing import Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Values that are public in this repository and must never protect a deployed server.
DEFAULT_ADMIN_PASSWORD = "admin123"
DEFAULT_ADMIN_SESSION_SECRET = "yurist_super_secure_session_secret_key_2026"
DEFAULT_INSTAGRAM_VERIFY_TOKEN = "yurist_instagram_verify_token"
_HOSTING_ENV_MARKERS = ("RAILWAY_ENVIRONMENT_NAME", "RAILWAY_ENVIRONMENT", "RAILWAY_PROJECT_ID")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    PROJECT_NAME: str = "Yurist LegalTech AI Bot"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False

    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug(cls, v: Any) -> bool:
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.lower() in ("true", "1", "yes", "debug", "dev")
        return bool(v)

    # Telegram Bot (valid token format: <digits>:<alphanumeric>)
    BOT_TOKEN: str = Field(default="1234567890:AAG_mock_bot_token_for_tests123456789")
    BOT_USERNAME: str = Field(default="yurist_bot")
    ADMIN_GROUP_ID: int | None = Field(default=None)
    LAWYER_TELEGRAM_ID: int | None = Field(default=None)
    ADMIN_TELEGRAM_IDS: str = Field(default="")  # Comma separated IDs
    ADMIN_API_KEY: str = Field(default="")  # Required in production for /api/v1 admin endpoints

    # "⚖️ Sudlar" section: a Google Sheet shared as "anyone with the link can view"
    COURTS_SHEET_ID: str = Field(default="")
    COURTS_SHEET_GID: str = Field(default="0")
    COURTS_STAFF_SHEET_ID: str = Field(default="")
    COURTS_STAFF_SHEET_GID: str = Field(default="0")
    # Services catalog: when set, the sheet replaces the admin-made catalog (same sharing rule)
    SERVICES_SHEET_ID: str = Field(default="")
    SERVICES_SHEET_GID: str = Field(default="0")

    # Admin Web Authentication
    ADMIN_USERNAME: str = Field(default="admin")
    # The defaults only serve local development: a deployed server refuses them (see
    # is_production, app.core.security and app.api.v1.auth).
    ADMIN_PASSWORD: str = Field(default=DEFAULT_ADMIN_PASSWORD)
    ADMIN_SESSION_SECRET: str = Field(default="")
    # Comma separated origins allowed to call the API from a browser; "*" keeps any origin.
    CORS_ALLOW_ORIGINS: str = Field(default="*")
    # CRM sessions last one day by default (security review: a stolen token should not live a week)
    ADMIN_TOKEN_EXPIRE_DAYS: int = 1

    # Server & Webhook
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    WEBHOOK_URL: str | None = None
    WEBHOOK_SECRET: str = Field(default="")
    # Public https address of this web service, for Telegram Mini Apps (e.g. the lawyer request
    # form). Empty: Railway's RAILWAY_PUBLIC_DOMAIN is used; neither set keeps the chat-only flow.
    WEBAPP_URL: str = Field(default="")

    @property
    def webapp_base_url(self) -> str:
        """https base address for Mini App pages, or "" when none is known."""
        base = self.WEBAPP_URL.strip().rstrip("/")
        if not base:
            domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip().strip("/")
            base = f"https://{domain}" if domain else ""
        # Telegram opens Mini Apps only over https
        return base if base.startswith("https://") else ""

    # Database & Redis
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/yurist_db"
    
    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def parse_database_url(cls, v: str) -> str:
        if v and v.startswith("postgres://"):
            return v.replace("postgres://", "postgresql+asyncpg://", 1)
        if v and v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+asyncpg://", 1)
        return v

    REDIS_URL: str = "redis://localhost:6379/0"

    # AI Configuration (Gemini primary, OpenAI fallback)
    GEMINI_API_KEY: str = Field(default="dummy_gemini_key")
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_FALLBACK_MODEL: str = "gemini-3.1-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-2"
    OPENAI_API_KEY: str = Field(default="dummy_openai_key")
    LLM_MODEL: str = "gemini-3.5-flash-lite"
    LLM_FAST_MODEL: str = "gemini-3.5-flash-lite"
    WHISPER_MODEL: str = "gemini-3.5-flash-lite"
    EMBEDDING_MODEL: str = "gemini-embedding-2"

    # Claude (hybrid: complex Instagram questions go to Claude, simple ones stay on Gemini)
    ANTHROPIC_API_KEY: str = Field(default="")
    CLAUDE_MODEL: str = "claude-sonnet-5-5"
    CLAUDE_ROUTER_MODEL: str = "claude-haiku-5-5"
    CLAUDE_EFFORT: str = "low"
    CLAUDE_MAX_TOKENS: int = 4096

    # RAG: articles farther than this cosine distance from the question are not used
    RAG_MAX_COSINE_DISTANCE: float = 0.6

    @property
    def claude_enabled(self) -> bool:
        return bool(self.ANTHROPIC_API_KEY.strip())

    # TolovAPI (@AvtoTolovApp): automatic card-payment confirmation for the lawyer request Mini App.
    # Both values come from the shop in the bot; they are read only here, on the server.
    TOLOVAPI_SHOP_ID: str = Field(default="")
    TOLOVAPI_SHOP_KEY: str = Field(default="")
    TOLOVAPI_BASE_URL: str = "https://tolovapi.uz/api/"

    @property
    def tolovapi_enabled(self) -> bool:
        return bool(self.TOLOVAPI_SHOP_ID.strip() and self.TOLOVAPI_SHOP_KEY.strip())

    # Business Rules
    FREE_QUESTIONS_LIMIT: int = 3
    BUSINESS_TAKEOVER_PAUSE_SECONDS: int = 1800  # 30 minutes
    REFERRAL_BONUS_QUESTIONS: int = 1
    INQUIRY_DEBOUNCE_SECONDS: float = 3.0  # seconds to aggregate consecutive messages

    # Instagram DM Automation
    INSTAGRAM_PAGE_ID: str = Field(default="")
    INSTAGRAM_BUSINESS_ACCOUNT_ID: str = Field(default="")
    INSTAGRAM_ACCESS_TOKEN: str = Field(default="")
    INSTAGRAM_APP_SECRET: str = Field(default="")
    INSTAGRAM_VERIFY_TOKEN: str = Field(default=DEFAULT_INSTAGRAM_VERIFY_TOKEN)
    INSTAGRAM_GRAPH_API_VERSION: str = "v21.0"
    INSTAGRAM_RATE_LIMIT_PER_HOUR: int = 750

    @property
    def is_production(self) -> bool:
        """True on a deployed server: ENVIRONMENT=production, or running on Railway.

        Security checks key off this, so a deploy that forgot ENVIRONMENT=production is still
        protected instead of silently running with development shortcuts.
        """
        if self.ENVIRONMENT.strip().lower() == "production":
            return True
        return any(os.environ.get(name) for name in _HOSTING_ENV_MARKERS)

    def production_config_problems(self) -> list[str]:
        """Missing or public-default secrets that a deployed server needs, as fix-it lines."""
        problems: list[str] = []
        if self.ADMIN_SESSION_SECRET.strip() in ("", DEFAULT_ADMIN_SESSION_SECRET):
            problems.append(
                "ADMIN_SESSION_SECRET is not set: set a long random value in Railway Variables "
                "(CRM logins last only until the next restart until you do)"
            )
        if self.ADMIN_PASSWORD.strip() in ("", DEFAULT_ADMIN_PASSWORD):
            problems.append(
                "ADMIN_PASSWORD is empty or the public default: set a strong one in Railway Variables "
                "(the CRM login with it is refused until you do, unless a password was changed in the CRM)"
            )
        if not self.INSTAGRAM_APP_SECRET.strip() and self.INSTAGRAM_ACCESS_TOKEN.strip():
            problems.append(
                "INSTAGRAM_APP_SECRET is not set: Instagram webhooks are refused until you set it in Railway Variables"
            )
        if self.INSTAGRAM_VERIFY_TOKEN.strip() == DEFAULT_INSTAGRAM_VERIFY_TOKEN:
            problems.append(
                "INSTAGRAM_VERIFY_TOKEN is the public default: set your own value in Railway Variables "
                "and in the Meta app before re-subscribing the webhook"
            )
        return problems



settings = Settings()
