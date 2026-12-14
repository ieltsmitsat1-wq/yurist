"""What a client sees about their own case in the «Ishim holati» Mini App.

Every query is filtered by the client's own ``users.id``, which the API takes from Telegram's
verified initData, never from the page. Only fields meant for the client leave this module:
the lawyer's internal notes, the assigned staff member, request notes and payment references
stay out.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.crm import CrmMatter
from app.db.models.lawyer_request import LawyerRequest
from app.db.models.transaction import Transaction
from app.db.models.user import User
from app.db.models.user_document import DIRECTION_SENT, UserDocument
from app.services.push_service import TASHKENT_TZ

MAX_MATTERS = 20
MAX_REQUESTS = 10
MAX_PAYMENTS = 10
MAX_DOCUMENTS = 15
SUMMARY_CHARS = 140

MATTER_STATUS = {
    "open": {"uz": "Ish yuritilmoqda", "ru": "Дело ведётся"},
    "closed": {"uz": "Yakunlangan", "ru": "Завершено"},
}
REQUEST_STATUS = {
    "new": {"uz": "Ko'rib chiqilmoqda", "ru": "На рассмотрении"},
    "accepted": {"uz": "Qabul qilindi", "ru": "Принято"},
    "called": {"uz": "Siz bilan bog'lanildi", "ru": "С вами связались"},
    "rejected": {"uz": "Rad etildi", "ru": "Отклонено"},
    "closed": {"uz": "Yakunlandi", "ru": "Завершено"},
}
PAYMENT_STATUS = {
    "pending": {"uz": "Kutilmoqda", "ru": "Ожидается"},
    "completed": {"uz": "To'langan", "ru": "Оплачено"},
    "failed": {"uz": "Amalga oshmadi", "ru": "Не прошёл"},
    "refunded": {"uz": "Qaytarildi", "ru": "Возвращён"},
}
PAYMENT_METHOD = {
    "telegram_stars": {"uz": "Telegram Stars", "ru": "Telegram Stars"},
    "p2p_card": {"uz": "Karta orqali", "ru": "Картой"},
    "tolovapi": {"uz": "Karta orqali", "ru": "Картой"},
    "payme": {"uz": "Payme", "ru": "Payme"},
    "click": {"uz": "Click", "ru": "Click"},
}


def client_lang(user: User | None, fallback: str | None = None) -> str:
    language = user.language if user else fallback
    return "ru" if language == "ru" else "uz"


def _label(table: dict[str, dict[str, str]], key: str, lang: str) -> str:
    entry = table.get(key)
    return entry[lang] if entry else key


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def format_local(value: datetime | None, with_time: bool = True) -> str | None:
    """Date (and time unless it is midnight) in Tashkent, e.g. "18.12.2026, 10:00"."""
    aware = _aware(value)
    if aware is None:
        return None
    local = aware.astimezone(TASHKENT_TZ)
    if with_time and (local.hour or local.minute):
        return local.strftime("%d.%m.%Y, %H:%M")
    return local.strftime("%d.%m.%Y")


def _days_left(value: datetime | None, now: datetime) -> int | None:
    aware = _aware(value)
    if aware is None or aware < now:
        return None
    return (aware.astimezone(TASHKENT_TZ).date() - now.astimezone(TASHKENT_TZ).date()).days


def _matter_sort_key(matter: CrmMatter) -> tuple[int, float]:
    due = _aware(matter.next_date)
    if matter.status == "open":
        return (0, due.timestamp() if due else float("inf"))
    created = _aware(matter.created_at)
    return (1, -(created.timestamp() if created else 0.0))


def _amount(value: Decimal | None) -> int:
    return int(value or 0)


async def case_overview(
    session: AsyncSession, user: User, lang: str, now: datetime | None = None
) -> dict[str, Any]:
    """The client's cases, requests, payments and documents, newest first, labels in ``lang``."""
    now = now or datetime.now(UTC)

    matters = (
        await session.execute(
            select(CrmMatter).where(CrmMatter.user_id == user.id).order_by(CrmMatter.id.desc())
        )
    ).scalars().all()
    ordered = sorted(matters, key=_matter_sort_key)[:MAX_MATTERS]

    requests = (
        await session.execute(
            select(LawyerRequest)
            .where(LawyerRequest.user_id == user.id)
            .order_by(LawyerRequest.id.desc())
            .limit(MAX_REQUESTS)
        )
    ).scalars().all()

    payments = (
        await session.execute(
            select(Transaction)
            .where(Transaction.user_id == user.id)
            .order_by(Transaction.id.desc())
            .limit(MAX_PAYMENTS)
        )
    ).scalars().all()

    documents = (
        await session.execute(
            select(UserDocument)
            .where(UserDocument.user_id == user.id)
            .order_by(UserDocument.id.desc())
            .limit(MAX_DOCUMENTS)
        )
    ).scalars().all()

    return {
        "lang": lang,
        "known": True,
        "matters": [
            {
                "title": m.title,
                "case_number": m.case_number,
                "court": m.court,
                "status": m.status if m.status in MATTER_STATUS else "open",
                "status_label": _label(MATTER_STATUS, m.status, lang),
                "next_date": format_local(m.next_date) if m.status == "open" else None,
                "next_date_label": m.next_date_label if m.status == "open" else None,
                "days_left": _days_left(m.next_date, now) if m.status == "open" else None,
            }
            for m in ordered
        ],
        "requests": [
            {
                "id": r.id,
                "date": format_local(r.created_at, with_time=False),
                "status": r.status,
                "status_label": _label(REQUEST_STATUS, r.status, lang),
                "summary": _short(r.summary),
            }
            for r in requests
        ],
        "payments": [
            {
                "amount": _amount(p.amount),
                "method_label": _label(PAYMENT_METHOD, p.payment_method, lang),
                "status": p.payment_status,
                "status_label": _label(PAYMENT_STATUS, p.payment_status, lang),
                "date": format_local(p.created_at, with_time=False),
            }
            for p in payments
        ],
        "documents": [
            {
                "id": d.id,
                "title": d.title,
                "date": format_local(d.created_at, with_time=False),
                "sent_by_me": d.direction == DIRECTION_SENT,
            }
            for d in documents
        ],
    }


def empty_overview(lang: str) -> dict[str, Any]:
    """For someone who has never used the bot: nothing to show."""
    return {"lang": lang, "known": False, "matters": [], "requests": [], "payments": [], "documents": []}


def _short(text: str | None) -> str:
    flat = " ".join((text or "").split())
    return flat if len(flat) <= SUMMARY_CHARS else flat[: SUMMARY_CHARS - 1].rstrip() + "…"


async def open_matters(session: AsyncSession, user: User) -> list[CrmMatter]:
    """The client's open cases, nearest date first (for the chat fallback)."""
    rows = (
        await session.execute(
            select(CrmMatter).where(CrmMatter.user_id == user.id, CrmMatter.status == "open")
        )
    ).scalars().all()
    return sorted(rows, key=_matter_sort_key)
