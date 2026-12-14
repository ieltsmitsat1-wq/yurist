"""Terms-of-use consent: which version is current, who accepted it, and the answer log."""

import time
from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.consent import (
    CONSENT_ACCEPTED,
    CONSENT_DECLINED,
    CONSENT_WITHDRAWN,
    UserConsent,
)
from app.db.models.user import User

# Raise this whenever the substance of the terms in app.bot.consent_texts changes:
# everyone who accepted an older version is asked again on their next message.
TERMS_VERSION = "2026-12-14"

# How long a positive check is trusted in memory before the database is read again.
_CACHE_SECONDS = 300.0
_accepted_until: dict[int, float] = {}


def reset_consent_cache() -> None:
    """Forget every cached answer (tests, and after a version bump at runtime)."""
    _accepted_until.clear()


class ConsentService:
    """Reads and appends rows of ``user_consents``; the newest row per user decides."""

    @staticmethod
    async def latest(session: AsyncSession, user_id: int) -> UserConsent | None:
        """The user's most recent answer, or None if they were never asked."""
        result = await session.execute(
            select(UserConsent)
            .where(UserConsent.user_id == user_id)
            .order_by(UserConsent.created_at.desc(), UserConsent.id.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def has_accepted(session: AsyncSession, user: User) -> bool:
        """True when the user's newest answer accepts the current terms version."""
        now = time.monotonic()
        if _accepted_until.get(user.id, 0.0) > now:
            return True
        row = await ConsentService.latest(session, user.id)
        ok = row is not None and row.action == CONSENT_ACCEPTED and row.terms_version == TERMS_VERSION
        if ok:
            _accepted_until[user.id] = now + _CACHE_SECONDS
        else:
            _accepted_until.pop(user.id, None)
        return ok

    @staticmethod
    async def _record(session: AsyncSession, user: User, action: str, language: str) -> UserConsent:
        row = UserConsent(
            user_id=user.id,
            telegram_id=user.telegram_id,
            terms_version=TERMS_VERSION,
            action=action,
            language=language if language in ("uz", "ru") else "uz",
        )
        session.add(row)
        await session.commit()
        return row

    @staticmethod
    async def accept(session: AsyncSession, user: User, language: str) -> UserConsent:
        row = await ConsentService._record(session, user, CONSENT_ACCEPTED, language)
        _accepted_until[user.id] = time.monotonic() + _CACHE_SECONDS
        return row

    @staticmethod
    async def decline(session: AsyncSession, user: User, language: str) -> UserConsent:
        _accepted_until.pop(user.id, None)
        return await ConsentService._record(session, user, CONSENT_DECLINED, language)

    @staticmethod
    async def withdraw(session: AsyncSession, user: User, language: str) -> UserConsent:
        _accepted_until.pop(user.id, None)
        return await ConsentService._record(session, user, CONSENT_WITHDRAWN, language)

    @staticmethod
    async def history(session: AsyncSession, user_id: int) -> list[UserConsent]:
        """Every answer of the user, oldest first: the record to show as proof."""
        result = await session.execute(
            select(UserConsent)
            .where(UserConsent.user_id == user_id)
            .order_by(UserConsent.created_at.asc(), UserConsent.id.asc())
        )
        return list(result.scalars().all())


def format_accepted_at(value: datetime) -> str:
    """Date and time of an answer for the user, in Tashkent time (UTC+5)."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(_TASHKENT).strftime("%d.%m.%Y %H:%M")


_TASHKENT = timezone(timedelta(hours=5))
