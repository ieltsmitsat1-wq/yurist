"""Authentication endpoints for Web Admin Dashboard."""

import hashlib
import hmac
import logging
import secrets
import time
from collections import deque
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import DEFAULT_ADMIN_PASSWORD, settings
from app.core.security import create_session_token, current_login, verify_admin_access
from app.db.models.admin_credential import AdminCredential
from app.db.session import get_db_session

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

_PBKDF2_ROUNDS = 600_000

# Failed-login limit: at most _MAX_FAILURES wrong attempts per client address within the window.
_MAX_FAILURES = 5
_FAILURE_WINDOW_SECONDS = 15 * 60
_failed_logins: dict[str, deque[float]] = {}


def _client_key(request: Request) -> str:
    """Client address: the last X-Forwarded-For hop, which the hosting proxy appends itself.

    Earlier hops come from the client and could be changed on every try to dodge the limit.
    """
    forwarded = request.headers.get("x-forwarded-for", "")
    hops = [hop.strip() for hop in forwarded.split(",") if hop.strip()]
    if hops:
        return hops[-1]
    return request.client.host if request.client else "unknown"


def _recent_failures(key: str, now: float) -> deque[float]:
    attempts = _failed_logins.setdefault(key, deque())
    while attempts and now - attempts[0] > _FAILURE_WINDOW_SECONDS:
        attempts.popleft()
    return attempts


def reset_login_limiter() -> None:
    """Forget all failed attempts (used by tests)."""
    _failed_logins.clear()


def _mask_login(username: str) -> str:
    """Log only a hint of a failed login name, in case a password was typed into it."""
    return f"{username[:2]}***" if username else "(empty)"


class LoginRequest(BaseModel):
    username: str
    password: str


class ChangeCredentialsRequest(BaseModel):
    current_password: str
    new_username: str = Field(min_length=3, max_length=100)
    new_password: str = Field(min_length=8, max_length=200)


def hash_password(password: str) -> str:
    """Hash a password as 'salt$hex' with PBKDF2-SHA256."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _PBKDF2_ROUNDS).hex()
    return f"{salt}${digest}"


def check_password(password: str, stored: str) -> bool:
    """Compare a password with a stored 'salt$hex' hash in constant time."""
    salt, _, digest = stored.partition("$")
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _PBKDF2_ROUNDS).hex()
    return hmac.compare_digest(candidate, digest)


async def credentials_match(db: AsyncSession, username: str, password: str) -> bool:
    """Check login against the CRM-set credentials, falling back to .env when none are set."""
    stored = await db.get(AdminCredential, 1)
    if stored is None:
        if settings.is_production and settings.ADMIN_PASSWORD.strip() in ("", DEFAULT_ADMIN_PASSWORD):
            logger.error(
                "CRM login refused: ADMIN_PASSWORD is empty or the public default. "
                "Set a strong ADMIN_PASSWORD in Railway Variables."
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Admin paroli sozlanmagan: Railway Variables'da ADMIN_PASSWORD qiymatini o'rnating",
            )
        valid_username = hmac.compare_digest(username, settings.ADMIN_USERNAME)
        valid_password = hmac.compare_digest(password, settings.ADMIN_PASSWORD)
        return valid_username and valid_password
    valid_username = hmac.compare_digest(username, stored.username)
    return check_password(password, stored.password_hash) and valid_username


async def current_username(db: AsyncSession) -> str:
    """Return the active dashboard login name."""
    stored = await db.get(AdminCredential, 1)
    return stored.username if stored else settings.ADMIN_USERNAME


class LoginResponse(BaseModel):
    ok: bool
    access_token: str
    token_type: str = "bearer"
    username: str


@router.post("/login", response_model=LoginResponse)
async def admin_login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Authenticate administrator with login and password and return session token."""
    username = payload.username.strip()
    password = payload.password.strip()

    client = _client_key(request)
    now = time.monotonic()
    failures = _recent_failures(client, now)
    if len(failures) >= _MAX_FAILURES:
        retry_after = int(_FAILURE_WINDOW_SECONDS - (now - failures[0])) + 1
        logger.warning("Admin login blocked for %s after %d failed attempts", client, len(failures))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Juda ko'p noto'g'ri urinish. Birozdan keyin qayta urinib ko'ring.",
            headers={"Retry-After": str(retry_after)},
        )

    if not await credentials_match(db, username, password):
        failures.append(now)
        logger.warning("Failed admin login attempt for username: %s", _mask_login(username))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Noto'g'ri login yoki parol kiritildi",
        )
    failures.clear()

    _, version = await current_login(db)
    token = _issue_token(username, version)
    logger.info("Admin user '%s' logged in successfully", username)

    return {
        "ok": True,
        "access_token": token,
        "token_type": "bearer",
        "username": username,
    }


def _issue_token(username: str, version: int) -> str:
    expires_in = settings.ADMIN_TOKEN_EXPIRE_DAYS * 86400
    return create_session_token(username=username, expires_in_seconds=expires_in, version=version)


@router.get("/me")
async def get_current_admin_info(
    _: bool = Depends(verify_admin_access),
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Verify session validity and return current admin identity."""
    return {
        "ok": True,
        "username": await current_username(db),
        "authenticated": True,
    }


@router.post("/change-credentials")
async def change_credentials(
    payload: ChangeCredentialsRequest,
    _: bool = Depends(verify_admin_access),
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Change the dashboard login and password; the current password is required."""
    username = await current_username(db)
    if not await credentials_match(db, username, payload.current_password.strip()):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Joriy parol noto'g'ri")

    new_username = payload.new_username.strip()
    new_password = payload.new_password.strip()
    if len(new_username) < 3 or len(new_password) < 8:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Login kamida 3, parol kamida 8 belgidan iborat bo'lsin",
        )

    stored = await db.get(AdminCredential, 1)
    if stored is None:
        # The first stored login starts at version 1, so tokens issued for the .env login
        # (version 0) stop working as soon as the password is changed.
        stored = AdminCredential(
            id=1, username=new_username, password_hash=hash_password(new_password), token_version=1
        )
        db.add(stored)
    else:
        stored.username = new_username
        stored.password_hash = hash_password(new_password)
        stored.token_version = (stored.token_version or 0) + 1
    await db.commit()
    logger.info("Admin credentials changed (login: %s); older sessions signed out", new_username)
    # Every older session is now invalid, including this one: hand back a fresh token.
    return {
        "ok": True,
        "username": new_username,
        "access_token": _issue_token(new_username, stored.token_version),
        "token_type": "bearer",
    }


@router.post("/logout")
async def admin_logout() -> dict[str, bool]:
    """Client logout confirmation."""
    return {"ok": True}


@router.post("/logout-all")
async def admin_logout_all(
    _: bool = Depends(verify_admin_access),
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, bool]:
    """Sign out every session of the dashboard login, this one included."""
    stored = await db.get(AdminCredential, 1)
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Avval CRM'da login va parolni o'zgartiring, keyin barcha sessiyalarni yopish mumkin",
        )
    stored.token_version = (stored.token_version or 0) + 1
    await db.commit()
    logger.warning("All CRM sessions were signed out (token version %d)", stored.token_version)
    return {"ok": True}
