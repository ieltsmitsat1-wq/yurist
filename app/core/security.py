"""Security dependencies, authentication, and session management for Yurist REST API."""

import base64
import hashlib
import hmac
import json
import logging
import secrets
import time
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import DEFAULT_ADMIN_SESSION_SECRET, settings
from app.db.models.admin_credential import AdminCredential
from app.db.session import get_db_session

logger = logging.getLogger(__name__)

api_key_header = APIKeyHeader(name="X-Admin-Key", auto_error=False)
bearer_security = HTTPBearer(auto_error=False)


_ephemeral_session_secret = secrets.token_urlsafe(48)
_warned_ephemeral_secret = False


def session_secret() -> bytes:
    """Key that signs CRM session tokens.

    ADMIN_SESSION_SECRET when it is set to a private value. Otherwise a random key made when
    the process starts: nobody can forge a token from public values (the old default, or the
    bot token, which has been in the repository), at the cost of logging everyone out on restart.
    """
    global _warned_ephemeral_secret
    configured = settings.ADMIN_SESSION_SECRET.strip()
    if configured and configured != DEFAULT_ADMIN_SESSION_SECRET:
        return configured.encode("utf-8")
    if not _warned_ephemeral_secret:
        _warned_ephemeral_secret = True
        logger.error(
            "ADMIN_SESSION_SECRET is not set (or is the public default). Using a temporary key, "
            "so CRM logins end at every restart. Set ADMIN_SESSION_SECRET in Railway Variables."
        )
    return _ephemeral_session_secret.encode("utf-8")


def create_session_token(
    username: str, expires_in_seconds: int = 86400, version: int = 0
) -> str:
    """Create a cryptographically signed HMAC-SHA256 session token.

    ``version`` is the login's current token_version: raising it in the database (password
    change, "log out everywhere") makes every older token invalid.
    """
    payload = {
        "sub": username,
        "ver": version,
        "exp": int(time.time()) + expires_in_seconds,
        "iat": int(time.time()),
    }
    encoded_payload = (
        base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        .decode("utf-8")
        .rstrip("=")
    )

    secret = session_secret()
    signature = hmac.new(secret, encoded_payload.encode("utf-8"), hashlib.sha256).hexdigest()

    return f"{encoded_payload}.{signature}"


def verify_session_token(token: str) -> str | None:
    """Verify signed session token. Returns username if valid, None otherwise."""
    payload = decode_session_token(token)
    return str(payload.get("sub", "")) if payload else None


def decode_session_token(token: str) -> dict[str, Any] | None:
    """Check the signature and expiry of a session token and return its payload."""
    try:
        parts = token.split(".")
        if len(parts) != 2:
            return None
        encoded_payload, signature = parts
        secret = session_secret()
        expected_sig = hmac.new(secret, encoded_payload.encode("utf-8"), hashlib.sha256).hexdigest()

        if not hmac.compare_digest(signature, expected_sig):
            return None

        # Add back padding if missing
        pad_len = 4 - (len(encoded_payload) % 4)
        if pad_len and pad_len != 4:
            encoded_payload += "=" * pad_len

        raw_json = base64.urlsafe_b64decode(encoded_payload.encode("utf-8")).decode("utf-8")
        payload = json.loads(raw_json)

        if not isinstance(payload, dict):
            return None

        exp = payload.get("exp")
        if not isinstance(exp, (int, float)) or exp < time.time():
            return None

        return payload
    except Exception as e:  # noqa: BLE001
        logger.debug("Session token verification failed: %s", e)
        return None


async def current_login(db: AsyncSession) -> tuple[str, int]:
    """The dashboard login name and its token_version (0 while the .env login is in use)."""
    stored = await db.get(AdminCredential, 1)
    if stored is None:
        return settings.ADMIN_USERNAME, 0
    return stored.username, stored.token_version or 0


async def session_is_current(db: AsyncSession, payload: dict[str, Any]) -> bool:
    """A token counts only for the current login name and the current token_version."""
    username, version = await current_login(db)
    token_version = payload.get("ver", 0)
    if not isinstance(token_version, int):
        return False
    return hmac.compare_digest(str(payload.get("sub", "")), username) and token_version == version


async def verify_admin_access(
    x_admin_key: Annotated[str | None, Security(api_key_header)] = None,
    bearer: Annotated[HTTPAuthorizationCredentials | None, Security(bearer_security)] = None,
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> bool:
    """Verify administrator and lawyer access for /api/v1 management endpoints.

    Authenticates via:
    - Web Session Token (from login page via Bearer or X-Admin-Key)
    - Programmatic API Key (ADMIN_API_KEY)
    """
    token: str | None = None
    if x_admin_key:
        token = x_admin_key.strip()
    elif bearer and bearer.credentials:
        token = bearer.credentials.strip()

    # 1. Check if token matches ADMIN_API_KEY
    if token and settings.ADMIN_API_KEY and hmac.compare_digest(token, settings.ADMIN_API_KEY):
        return True

    # 2. Check if token is a valid signed session token for the current login and version
    payload = decode_session_token(token) if token else None
    if payload is not None:
        if await session_is_current(db, payload):
            return True
        logger.warning("Rejected a session token issued before a password change or logout.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessiya tugagan: qaytadan kiring",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # A deployed server (ENVIRONMENT=production or running on Railway) always requires
    # a valid session token or API key.
    if settings.is_production:
        logger.warning("Unauthorized admin access attempt in production.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kirish taqiqlangan: avtorizatsiyadan o'ting",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # In development/test mode: if ADMIN_API_KEY is configured, enforce it
    if settings.ADMIN_API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing administrative credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Local development only: no credentials configured, so the API stays open on this machine.
    return True
