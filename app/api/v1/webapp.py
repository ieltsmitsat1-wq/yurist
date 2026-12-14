"""Telegram Mini App for the client's request to the lawyer (TZ F5).

The page is served by this API, so it lives on the same public address as the backend and needs
no separate hosting. Every call from the page carries Telegram's ``initData``; the server checks
its signature with the bot token, so nobody can send a request in another person's name.
"""

import json
import logging
import time
from collections import deque
from datetime import UTC
from pathlib import Path
from typing import Annotated, Any

from aiogram.utils.web_app import WebAppInitData, safe_parse_webapp_init_data
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import _client_key
from app.bot.bot_instance import bot
from app.bot.handlers.public import lawyer_request as lr
from app.core.config import settings
from app.db.models.transaction import Transaction
from app.db.models.user import User
from app.db.session import get_db_session
from app.services import lawyer_payment, tolovapi
from app.services.consent_service import ConsentService
from app.services.user_profile import match_region, remember_region

logger = logging.getLogger(__name__)

SessionDep = Annotated[AsyncSession, Depends(get_db_session)]

page_router = APIRouter(tags=["webapp"])
router = APIRouter(prefix="/webapp/lawyer-request", tags=["webapp"])

_STATIC = Path(__file__).resolve().parents[2] / "webapp"
_PAGE_HTML = (_STATIC / "lawyer_request.html").read_text(encoding="utf-8")
_PAGE_JS = (_STATIC / "lawyer_request.js").read_text(encoding="utf-8")

# initData older than this is refused, so a leaked copy cannot be replayed for long.
INIT_DATA_MAX_AGE_SECONDS = 24 * 3600

# Limits on what one request may carry
MAX_FILES = 5
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TOTAL_BYTES = 20 * 1024 * 1024
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".pdf", ".doc", ".docx", ".txt"}

# Rate limits: requests per Telegram user, and failed signature checks per client address.
_MAX_SUBMITS = 3
_SUBMIT_WINDOW_SECONDS = 10 * 60
_MAX_BAD_SIGNATURES = 10
_BAD_SIGNATURE_WINDOW_SECONDS = 15 * 60
_MAX_PAYMENT_STARTS = 6
_PAYMENT_WINDOW_SECONDS = 10 * 60
_submits: dict[int, deque[float]] = {}
_payment_starts: dict[int, deque[float]] = {}
_bad_signatures: dict[str, deque[float]] = {}

_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self' https://telegram.org; style-src 'unsafe-inline'; "
        "connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


# Largest body the submit endpoint accepts: the files plus room for the text fields
MAX_BODY_BYTES = MAX_TOTAL_BYTES + 512 * 1024


def body_too_large(path: str, content_length: str | None) -> bool:
    """True for a Mini App POST whose body is missing a length or exceeds MAX_BODY_BYTES.

    Checked by middleware before the body is read, so an oversized upload is refused unread.
    """
    if not path.startswith("/api/v1/webapp/"):
        return False
    if content_length is None or not content_length.isdigit():
        return True
    return int(content_length) > MAX_BODY_BYTES


def reset_webapp_limiters() -> None:
    """Forget all rate-limit records (used by tests)."""
    _submits.clear()
    _payment_starts.clear()
    _bad_signatures.clear()


def _recent(store: dict[Any, deque[float]], key: Any, window: float, now: float) -> deque[float]:
    events = store.setdefault(key, deque())
    while events and now - events[0] > window:
        events.popleft()
    return events


def _form_options() -> dict[str, Any]:
    """The choices the chat flow offers, so the form offers exactly the same ones."""
    return {
        "regions": lr.REGIONS,
        "officeRegions": [i for i, name in enumerate(lr.REGIONS["uz"]) if name in lr.OFFICE_REGIONS],
        "visitLabels": lr.VISIT_LABELS,
        "contactTimes": lr.CONTACT_TIMES,
        "maxSummary": lr.MAX_SUMMARY,
        "maxFiles": MAX_FILES,
        "maxFileBytes": MAX_FILE_BYTES,
        "maxTotalBytes": MAX_TOTAL_BYTES,
        "accept": ",".join(sorted(ALLOWED_EXTENSIONS)),
    }


def render_page() -> str:
    # "</" is escaped so no option text can close the <script> block that holds the JSON
    options = json.dumps(_form_options(), ensure_ascii=False).replace("</", "<\\/")
    return _PAGE_HTML.replace("__FORM_OPTIONS__", options)


@page_router.get(lr.WEBAPP_PATH, response_class=HTMLResponse, include_in_schema=False)
async def lawyer_request_page() -> HTMLResponse:
    return HTMLResponse(render_page(), headers=_SECURITY_HEADERS)


@page_router.get(f"{lr.WEBAPP_PATH}.js", include_in_schema=False)
async def lawyer_request_script() -> Response:
    return Response(_PAGE_JS, media_type="application/javascript", headers=_SECURITY_HEADERS)


def verify_init_data(init_data: str, request: Request, now: float | None = None) -> WebAppInitData:
    """Check Telegram's signature and age of initData; 401 if either fails."""
    now = time.time() if now is None else now
    client = _client_key(request)
    failures = _recent(_bad_signatures, client, _BAD_SIGNATURE_WINDOW_SECONDS, now)
    if len(failures) >= _MAX_BAD_SIGNATURES:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts")
    try:
        data = safe_parse_webapp_init_data(settings.BOT_TOKEN, init_data)
    except ValueError:
        failures.append(now)
        logger.warning("Mini App request with an invalid signature from %s", client)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid init data") from None
    auth_date = data.auth_date if data.auth_date.tzinfo else data.auth_date.replace(tzinfo=UTC)
    age = now - auth_date.timestamp()
    if data.user is None or age > INIT_DATA_MAX_AGE_SECONDS or age < -300:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Expired init data")
    return data


async def _client(session: AsyncSession, data: WebAppInitData, *, require_consent: bool = True) -> User:
    """The bot's user behind the initData; 403 until they have shared a phone number in the bot
    and accepted the current terms of use."""
    assert data.user is not None
    user = (
        await session.execute(select(User).where(User.telegram_id == data.user.id))
    ).scalar_one_or_none()
    if user is None or not user.phone_number:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "phone_required")
    if require_consent and not await ConsentService.has_accepted(session, user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "consent_required")
    return user


@router.post("/session")
async def form_session(
    request: Request, session: SessionDep, init_data: Annotated[str, Form(max_length=4096)]
) -> dict[str, Any]:
    """What the form needs about the client: language and the region they picked before."""
    data = verify_init_data(init_data, request)
    assert data.user is not None
    user = (
        await session.execute(select(User).where(User.telegram_id == data.user.id))
    ).scalar_one_or_none()
    return {
        "lang": "ru" if user and user.language == "ru" else "uz",
        "region": match_region(user.region, lr.REGIONS["uz"]) if user else None,
        "has_phone": bool(user and user.phone_number),
        "has_consent": bool(user and await ConsentService.has_accepted(session, user)),
    }


async def _read_uploads(files: list[UploadFile]) -> list[lr.Upload]:
    if len(files) > MAX_FILES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "too_many_files")
    uploads: list[lr.Upload] = []
    total = 0
    for item in files:
        name = Path(item.filename or "fayl").name[:100] or "fayl"
        if Path(name).suffix.lower() not in ALLOWED_EXTENSIONS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "file_type")
        content = await item.read(MAX_FILE_BYTES + 1)
        if len(content) > MAX_FILE_BYTES:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "file_too_large")
        total += len(content)
        if total > MAX_TOTAL_BYTES:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "files_too_large")
        if content:
            uploads.append((name, content))
    return uploads


@router.post("")
async def submit_form(
    request: Request,
    session: SessionDep,
    init_data: Annotated[str, Form(max_length=4096)],
    region: Annotated[int, Form(ge=0)],
    contact_time: Annotated[int, Form(ge=0)],
    summary: Annotated[str, Form(max_length=lr.MAX_SUMMARY)],
    visit: Annotated[str, Form(max_length=10)] = "phone",
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> dict[str, Any]:
    """Create the lawyer request from the form, exactly as the chat flow does."""
    data = verify_init_data(init_data, request)
    user = await _client(session, data)
    lang = "ru" if user.language == "ru" else "uz"

    regions = lr.REGIONS[lang]
    contact_options = lr.CONTACT_TIMES[lang]
    text = summary.strip()
    if region >= len(regions) or contact_time >= len(contact_options) or visit not in lr.VISIT_LABELS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid_choice")
    if not text:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "summary_required")
    if visit == "office" and not lr.offers_office(region):
        visit = "phone"
    uploads = await _read_uploads(files or [])

    now = time.time()
    submits = _recent(_submits, user.telegram_id, _SUBMIT_WINDOW_SECONDS, now)
    if len(submits) >= _MAX_SUBMITS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too_many_requests")
    submits.append(now)

    await remember_region(session, user, lr.REGIONS["uz"][region])
    try:
        lawyer_request, service, price = await lr.create_request(
            bot,
            session,
            user,
            lang=lang,
            region=regions[region],
            visit=visit,
            contact_choice=contact_options[contact_time],
            summary=text,
            uploads=uploads,
        )
    except Exception as e:  # noqa: BLE001
        logger.error("Mini App lawyer request failed: %s", e)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "failed") from None

    payable = False
    if service is not None:
        try:
            payable = await lawyer_payment.open_for_request(session, user, lawyer_request, service.price)
        except Exception as e:  # noqa: BLE001
            logger.error("Could not prepare payment for request #%d: %s", lawyer_request.id, e)

    # Payment happens in the Mini App, so the chat gets only a short note that the request arrived
    try:
        await bot.send_message(user.telegram_id, lr.tr("sent", lang, id=lawyer_request.id))
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not confirm Mini App request #%d in chat: %s", lawyer_request.id, e)
    await lr.log_request(session, user, lawyer_request)
    return {"id": lawyer_request.id, "price": price if service else None, "payable": payable}


async def _payment_transaction(
    session: AsyncSession, request: Request, init_data: str, request_id: int, *, require_consent: bool = True
) -> Transaction:
    data = verify_init_data(init_data, request)
    user = await _client(session, data, require_consent=require_consent)
    tx = await lawyer_payment.find_transaction(session, user, request_id)
    if tx is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no_payment")
    return tx


@router.post("/{request_id}/payment")
async def start_payment(
    request_id: int,
    request: Request,
    session: SessionDep,
    init_data: Annotated[str, Form(max_length=4096)],
) -> dict[str, Any]:
    """Open (or show again) the card payment for the client's own request."""
    tx = await _payment_transaction(session, request, init_data, request_id)
    if not tolovapi.is_configured():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "payment_unavailable")
    if tx.payment_status != "completed" and lawyer_payment.payment_view(tx)["status"] != "pending":
        now = time.time()
        starts = _recent(_payment_starts, tx.user_id, _PAYMENT_WINDOW_SECONDS, now)
        if len(starts) >= _MAX_PAYMENT_STARTS:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too_many_requests")
        starts.append(now)
    try:
        return await lawyer_payment.start_payment(session, tx, request_id)
    except tolovapi.TolovApiError as e:
        logger.warning("TolovAPI payment for request #%d failed: %s", request_id, e)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "payment_unavailable") from None


@router.post("/{request_id}/payment/status")
async def payment_status(
    request_id: int,
    request: Request,
    session: SessionDep,
    init_data: Annotated[str, Form(max_length=4096)],
) -> dict[str, Any]:
    """Where the payment stands; the server, not the page, asks TolovAPI.

    Open without current consent, so a payment already made is never left unconfirmed."""
    tx = await _payment_transaction(session, request, init_data, request_id, require_consent=False)
    return lawyer_payment.payment_view(tx)
