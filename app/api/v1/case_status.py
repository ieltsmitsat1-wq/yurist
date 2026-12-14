"""Telegram Mini App «Ishim holati»: a client sees the state of their own case.

The page holds no data and no secrets. Every call carries Telegram's ``initData``; the server
checks its signature (``verify_init_data``) and looks up the client by the Telegram ID inside
it, so a client can only ever read their own cases, requests, payments and documents.
"""

import logging
import time
from collections import deque
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.webapp import _SECURITY_HEADERS, _recent, verify_init_data
from app.bot.bot_instance import bot
from app.bot.handlers.public.case_status import WEBAPP_PATH
from app.db.models.user import User
from app.db.session import get_db_session
from app.services import case_status_service as cs
from app.services.consent_service import ConsentService
from app.services.user_document_service import UserDocumentService

logger = logging.getLogger(__name__)

SessionDep = Annotated[AsyncSession, Depends(get_db_session)]

page_router = APIRouter(tags=["webapp"])
router = APIRouter(prefix="/webapp/case-status", tags=["webapp"])

_STATIC = Path(__file__).resolve().parents[2] / "webapp"
_PAGE_HTML = (_STATIC / "case_status.html").read_text(encoding="utf-8")
_PAGE_JS = (_STATIC / "case_status.js").read_text(encoding="utf-8")

# Documents a client may ask the bot to send back to their chat
_MAX_DOC_SENDS = 10
_DOC_SEND_WINDOW_SECONDS = 10 * 60
_doc_sends: dict[int, deque[float]] = {}


def reset_case_status_limiters() -> None:
    """Forget rate-limit records (used by tests)."""
    _doc_sends.clear()


@page_router.get(WEBAPP_PATH, response_class=HTMLResponse, include_in_schema=False)
async def case_status_page() -> HTMLResponse:
    return HTMLResponse(_PAGE_HTML, headers=_SECURITY_HEADERS)


@page_router.get(f"{WEBAPP_PATH}.js", include_in_schema=False)
async def case_status_script() -> Response:
    return Response(_PAGE_JS, media_type="application/javascript", headers=_SECURITY_HEADERS)


async def _user_for(session: AsyncSession, telegram_id: int) -> User | None:
    """The client behind the initData; None until they have accepted the terms of use."""
    user = (
        await session.execute(select(User).where(User.telegram_id == telegram_id))
    ).scalar_one_or_none()
    if user is None or not await ConsentService.has_accepted(session, user):
        return None
    return user


@router.post("")
async def case_status(
    request: Request, session: SessionDep, init_data: Annotated[str, Form(max_length=4096)]
) -> dict[str, Any]:
    """The signed-in client's own case overview."""
    data = verify_init_data(init_data, request)
    assert data.user is not None
    user = await _user_for(session, data.user.id)
    if user is None:
        return cs.empty_overview(cs.client_lang(None, data.user.language_code))
    return await cs.case_overview(session, user, cs.client_lang(user))


@router.post("/documents/{document_id}/send")
async def send_document(
    document_id: int,
    request: Request,
    session: SessionDep,
    init_data: Annotated[str, Form(max_length=4096)],
) -> dict[str, bool]:
    """Send one of the client's own documents back to their chat with the bot."""
    data = verify_init_data(init_data, request)
    assert data.user is not None
    user = await _user_for(session, data.user.id)
    doc = await UserDocumentService.get_for_user(session, user.id, document_id) if user else None
    if user is None or doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")

    now = time.time()
    sends = _recent(_doc_sends, user.telegram_id, _DOC_SEND_WINDOW_SECONDS, now)
    if len(sends) >= _MAX_DOC_SENDS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too_many_requests")
    sends.append(now)

    try:
        if doc.kind == "fine" and doc.file_name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            await bot.send_photo(user.telegram_id, doc.telegram_file_id, caption=doc.title)
        else:
            await bot.send_document(user.telegram_id, doc.telegram_file_id, caption=doc.title)
    except Exception as e:  # noqa: BLE001
        logger.warning("Mini App could not resend document %s: %s", doc.id, e)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "failed") from None
    return {"ok": True}
