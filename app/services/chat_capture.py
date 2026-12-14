"""Record every private-chat message of a bot update in the CRM history.

Handlers used to save messages one by one with ``ChatService.log_message``, so every section,
button press or media type that forgot the call never reached the CRM. This module saves them
centrally:

* the client's incoming message (any content type) or button press is written as soon as the
  update passes the terms-of-use gate (``ChatCaptureMiddleware``);
* every message the bot sends to a private chat while handling that update is written by the
  request middleware (``ChatCaptureRequestMiddleware``), including messages sent to another
  user, such as a lawyer's corrected answer delivered to the client.

Handlers that still call ``ChatService.log_message`` keep working: the call takes over the row
that was already written for the same message (``claim_*``), so nothing is stored twice.
"""

import html
import logging
import re
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from datetime import UTC, datetime

from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models.chat_message import ChatMessage
from app.db.models.user import User
from app.db.session import AsyncSessionLocal

logger = logging.getLogger(__name__)

# Separate sessions keep capture writes from committing a handler's half-finished changes.
session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal

_TAG_RE = re.compile(r"<[^>]+>")
MAX_TEXT = 4000


@dataclass
class _Row:
    chat_id: int
    norm: str
    row_id: int


@dataclass
class CaptureContext:
    """State of one update: who acts, which rows were written and which are still unmatched."""

    actor_telegram_id: int
    actor_is_staff: bool = False
    incoming_row_id: int | None = None
    incoming_claimed: bool = False
    is_callback: bool = False
    # Bot messages written by the request middleware that no handler has logged yet
    auto_rows: list[_Row] = field(default_factory=list)
    # Bot messages a handler logged that the request middleware has not seen yet
    handler_rows: list[_Row] = field(default_factory=list)


current_capture: ContextVar[CaptureContext | None] = ContextVar("chat_capture", default=None)


def normalize(text: str | None) -> str:
    """Compare a handler's HTML text with the plain text Telegram returns."""
    if not text:
        return ""
    plain = html.unescape(_TAG_RE.sub("", text))
    return " ".join(plain.split())


def _clip(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[: MAX_TEXT - 1] + "…"


def describe_message(message: Message) -> tuple[str, str, str | None]:
    """Return (message_type, readable text, file_id) for any kind of Telegram message."""
    caption = (message.caption or "").strip()

    def with_caption(label: str) -> str:
        return f"{label}\n{caption}" if caption else label

    if message.text:
        return "text", message.text, None
    if message.photo:
        return "photo", with_caption("[📷 Rasm]"), message.photo[-1].file_id
    if message.document:
        name = message.document.file_name or "fayl"
        return "document", with_caption(f"[📄 Hujjat: {name}]"), message.document.file_id
    if message.voice:
        return "voice", with_caption("[🎤 Ovozli xabar]"), message.voice.file_id
    if message.audio:
        title = message.audio.title or message.audio.file_name or "audio"
        return "audio", with_caption(f"[🎵 Audio: {title}]"), message.audio.file_id
    if message.video:
        return "video", with_caption("[🎬 Video]"), message.video.file_id
    if message.video_note:
        return "video_note", "[⏺ Video xabar]", message.video_note.file_id
    if message.animation:
        return "animation", with_caption("[🎞 GIF]"), message.animation.file_id
    if message.sticker:
        return "sticker", f"[Stiker {message.sticker.emoji or ''}]".replace(" ]", "]"), None
    if message.contact:
        phone = message.contact.phone_number
        name = " ".join(
            p for p in (message.contact.first_name, message.contact.last_name) if p
        )
        return "contact", f"[📱 Kontakt: {name} {phone}]".replace("  ", " "), None
    if message.venue:
        return "location", f"[📍 Manzil: {message.venue.title}, {message.venue.address}]", None
    if message.location:
        loc = message.location
        return "location", f"[📍 Joylashuv: {loc.latitude:.5f}, {loc.longitude:.5f}]", None
    if message.web_app_data:
        return "webapp", f"[🧩 Mini App: {message.web_app_data.data}]", None
    if message.successful_payment:
        pay = message.successful_payment
        return "payment", f"[💳 To'lov: {pay.total_amount} {pay.currency}]", None
    if message.poll:
        return "poll", f"[📊 So'rovnoma: {message.poll.question}]", None
    if message.dice:
        return "dice", f"[{message.dice.emoji} {message.dice.value}]", None
    if caption:
        return "text", caption, None
    return "other", f"[{message.content_type}]", None


def describe_callback(callback: CallbackQuery) -> str:
    """Readable text for a button press: the button's own label when it can be found."""
    data = callback.data or ""
    message = callback.message
    markup = getattr(message, "reply_markup", None) if isinstance(message, Message) else None
    for row in getattr(markup, "inline_keyboard", None) or []:
        for button in row:
            if button.callback_data == data:
                return f"🔘 {button.text}"
    return f"🔘 [{data}]" if data else "🔘 [tugma]"


async def _user_id_for(session: AsyncSession, telegram_id: int) -> int | None:
    result = await session.execute(select(User.id).where(User.telegram_id == telegram_id))
    return result.scalar_one_or_none()


async def _insert(
    *,
    user_id: int,
    telegram_id: int,
    sender_type: str,
    message_type: str,
    text: str,
    media_url: str | None,
    telegram_message_id: int | None,
) -> int:
    async with session_factory() as session:
        row = ChatMessage(
            user_id=user_id,
            telegram_id=telegram_id,
            sender_type=sender_type,
            message_type=message_type,
            text=_clip(text),
            media_url=media_url,
            telegram_message_id=telegram_message_id,
            created_at=datetime.now(UTC),
        )
        session.add(row)
        await session.commit()
        return row.id


async def record_incoming(
    ctx: CaptureContext,
    user: User,
    *,
    message_type: str,
    text: str,
    media_url: str | None = None,
    telegram_message_id: int | None = None,
) -> None:
    """Write the client's message or button press before any handler runs."""
    try:
        ctx.incoming_row_id = await _insert(
            user_id=user.id,
            telegram_id=user.telegram_id,
            sender_type="user",
            message_type=message_type,
            text=text,
            media_url=media_url,
            telegram_message_id=telegram_message_id,
        )
    except Exception:
        logger.exception("Could not save incoming message of %s", user.telegram_id)


async def record_outgoing(ctx: CaptureContext, message: Message) -> None:
    """Write a message the bot sent to a private chat while handling this update."""
    if message.chat.type != "private":
        return
    message_type, text, media_url = describe_message(message)
    norm = normalize(text)
    chat_id = message.chat.id
    for pending in ctx.handler_rows:
        if pending.chat_id == chat_id and pending.norm == norm:
            ctx.handler_rows.remove(pending)
            return
    sender = "lawyer" if ctx.actor_is_staff and chat_id != ctx.actor_telegram_id else "bot"
    try:
        async with session_factory() as session:
            user_id = await _user_id_for(session, chat_id)
        if user_id is None:
            return
        row_id = await _insert(
            user_id=user_id,
            telegram_id=chat_id,
            sender_type=sender,
            message_type=message_type,
            text=text,
            media_url=media_url,
            telegram_message_id=message.message_id,
        )
    except Exception:
        logger.exception("Could not save outgoing message to %s", chat_id)
        return
    ctx.auto_rows.append(_Row(chat_id=chat_id, norm=norm, row_id=row_id))


async def claim_logged_message(
    session: AsyncSession,
    *,
    telegram_id: int,
    sender_type: str,
    text: str | None,
    message_type: str,
    telegram_message_id: int | None,
    media_url: str | None,
) -> ChatMessage | None:
    """Let a handler's ``log_message`` reuse the row this module already wrote.

    Returns the existing row (updated with the handler's wording) or None when the handler's
    call should insert a new row as before.
    """
    ctx = current_capture.get()
    if ctx is None:
        return None

    row_id: int | None = None
    if sender_type == "user":
        if (
            telegram_id != ctx.actor_telegram_id
            or ctx.incoming_row_id is None
            or ctx.incoming_claimed
        ):
            return None
        ctx.incoming_claimed = True
        row_id = ctx.incoming_row_id
    else:
        norm = normalize(text)
        for pending in ctx.auto_rows:
            if pending.chat_id == telegram_id and pending.norm == norm:
                ctx.auto_rows.remove(pending)
                row_id = pending.row_id
                break
        if row_id is None:
            return None

    row = await session.get(ChatMessage, row_id)
    if row is None:
        return None
    if text:
        row.text = text
    if sender_type == "user":
        # The handler knows best what the client sent (e.g. "[To'lov cheki ...]")
        if message_type != "text" or row.message_type == "other":
            row.message_type = message_type
        if media_url:
            row.media_url = media_url
        if telegram_message_id and not row.telegram_message_id:
            row.telegram_message_id = telegram_message_id
    else:
        row.sender_type = sender_type
    await session.commit()
    await session.refresh(row)
    return row


def remember_handler_row(telegram_id: int, sender_type: str, text: str | None, row_id: int) -> None:
    """A handler logged a bot message before sending it: the send must not add it again."""
    ctx = current_capture.get()
    if ctx is None or sender_type == "user":
        return
    ctx.handler_rows.append(_Row(chat_id=telegram_id, norm=normalize(text), row_id=row_id))


def start_capture(
    actor_telegram_id: int, *, actor_is_staff: bool, is_callback: bool
) -> tuple[CaptureContext, Token[CaptureContext | None]]:
    """Open a capture for one update; returns the token for ``current_capture.reset``."""
    ctx = CaptureContext(
        actor_telegram_id=actor_telegram_id,
        actor_is_staff=actor_is_staff,
        is_callback=is_callback,
    )
    return ctx, current_capture.set(ctx)
