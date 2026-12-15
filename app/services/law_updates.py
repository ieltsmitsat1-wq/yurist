"""Weekly digest of new and amended legislation from Lex.uz, sent to every bot user.

Source: the official RSS feeds of Lex.uz, the national database of legislation
(``https://lex.uz/uz/rss`` in Uzbek, ``https://lex.uz/ru/rss`` in Russian). Each feed item is
one document published on Lex.uz: its title, a short line with the issuing body, number and
dates, and the link to the document. The digest repeats those words as they are; nothing is
summarised or written by an AI, so every line can be checked on Lex.uz.

Sending follows Telegram's limits for bulk messages (about 30 per second): one message every
``SEND_INTERVAL_SECONDS``, a wait on 429 ``retry_after``, and users who blocked the bot or
deleted their account are recorded and skipped. Every user's outcome is stored, so a restart
in the middle of a broadcast resumes where it stopped and nobody gets the digest twice.
"""

import asyncio
import html
import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import httpx
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from lxml import etree
from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.models.consent import CONSENT_ACCEPTED, UserConsent
from app.db.models.law_update import (
    DELIVERY_BLOCKED,
    DELIVERY_FAILED,
    DELIVERY_SENT,
    DIGEST_EMPTY,
    DIGEST_SENDING,
    DIGEST_SENT,
    LawDigest,
    LawDigestConfig,
    LawDigestDelivery,
    LawUpdateOptOut,
)
from app.db.models.push import PushSetting
from app.db.models.user import User
from app.services import push_service

logger = logging.getLogger(__name__)

LANGS: tuple[str, ...] = ("uz", "ru")
FEED_URLS: dict[str, str] = {"uz": "https://lex.uz/uz/rss", "ru": "https://lex.uz/ru/rss"}
# "Qonunchilikdagi yangiliklar" / "Новое в законодательстве": the full list on Lex.uz
ALL_NEWS_URLS: dict[str, str] = {
    "uz": "https://lex.uz/uz/search/unique",
    "ru": "https://lex.uz/ru/search/unique",
}
LEX_ORIGIN = "https://lex.uz"
_DOC_PATH = re.compile(r"^/(?:uz|ru|oz|en)/docs/-?\d+/?$")

# Uzbekistan has no DST: a fixed offset avoids depending on the tzdata package.
TASHKENT_TZ = timezone(timedelta(hours=5))
PERIOD = timedelta(days=7)
# A slot missed by more than this (bot was down, or the digest was switched on later in the
# week) is skipped: an old digest arriving days late would read as news.
START_GRACE = timedelta(hours=24)

FETCH_TIMEOUT_SECONDS = 30.0
MAX_FEED_BYTES = 5 * 1024 * 1024
USER_AGENT = "Mozilla/5.0 (compatible; yurist-bot-law-updates/1.0)"

TELEGRAM_TEXT_LIMIT = 4096
TEXT_BUDGET = 3900  # leaves room for the closing lines
TITLE_MAX_CHARS = 300
DETAILS_MAX_CHARS = 200

SEND_INTERVAL_SECONDS = 0.05  # ~20 messages/s, under Telegram's ~30/s broadcast limit
MAX_RETRY_AFTER_ATTEMPTS = 3
RECIPIENT_BATCH = 500

MIN_ITEMS, MAX_ITEMS = 3, 20

OFF_CALLBACK = "lawupd:off"
TOGGLE_CALLBACK = "lawupd:toggle"

SendFunc = Callable[[int, str, InlineKeyboardMarkup], Awaitable[object]]
FetchFunc = Callable[[str], Awaitable[bytes]]

_broadcast_lock = asyncio.Lock()
_sleep = asyncio.sleep  # replaced in tests


class FeedError(Exception):
    """The Lex.uz feed could not be fetched or read."""


@dataclass(frozen=True)
class LawUpdate:
    """One document from the Lex.uz feed, in the feed's own words."""

    title: str
    details: str
    url: str
    published_at: datetime
    is_amendment: bool


# ---------------------------------------------------------------- feed


def _clean(text: str | None) -> str:
    return " ".join((text or "").split())


def _norm_apostrophes(text: str) -> str:
    return re.sub(r"[‘’ʻʼ`´']", "'", text.lower())


# Words Lex.uz uses in the titles of documents that change or repeal other documents.
_AMENDMENT_MARKERS: tuple[str, ...] = (
    "o'zgartirish",
    "qo'shimcha",
    "o'z kuchini yo'qotgan",
    "ўзгартириш",
    "қўшимча",
    "ўз кучини йўқотган",
    "изменени",
    "дополнени",
    "утратившим",
    "утратившими",
)


def is_amendment(title: str) -> bool:
    """True when the title says the document amends, supplements or repeals other acts."""
    norm = _norm_apostrophes(title)
    return any(marker in norm for marker in _AMENDMENT_MARKERS)


def _absolute_lex_url(link: str) -> str | None:
    """Only Lex.uz document links are kept; anything else in the feed is dropped."""
    link = link.strip()
    if link.startswith(LEX_ORIGIN + "/"):
        link = link[len(LEX_ORIGIN) :]
    if not _DOC_PATH.match(link):
        return None
    return LEX_ORIGIN + link


def parse_feed(raw: bytes) -> list[LawUpdate]:
    """Read a Lex.uz RSS feed. Items without a title, a Lex.uz link or a date are skipped."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, recover=False)
    try:
        root = etree.fromstring(raw.lstrip(b"\xef\xbb\xbf").lstrip(), parser=parser)
    except etree.XMLSyntaxError as exc:
        raise FeedError(f"Feed is not valid XML: {exc}") from exc
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise FeedError("Feed is not an RSS document")

    items: list[LawUpdate] = []
    for node in channel.findall("item"):
        title = _clean(node.findtext("title"))
        url = _absolute_lex_url(node.findtext("link") or node.findtext("guid") or "")
        raw_date = (node.findtext("pubDate") or "").strip()
        if not title or url is None or not raw_date:
            continue
        try:
            published = parsedate_to_datetime(raw_date)
        except (TypeError, ValueError):
            continue
        if published.tzinfo is None:
            published = published.replace(tzinfo=UTC)
        items.append(
            LawUpdate(
                title=title,
                details=_clean(node.findtext("description")),
                url=url,
                published_at=published.astimezone(UTC),
                is_amendment=is_amendment(title),
            )
        )
    return items


async def fetch_feed(url: str) -> bytes:
    """Download a feed from Lex.uz (only lex.uz addresses are accepted)."""
    if not url.startswith(LEX_ORIGIN + "/"):
        raise FeedError(f"Not a Lex.uz address: {url}")
    try:
        async with httpx.AsyncClient(
            timeout=FETCH_TIMEOUT_SECONDS, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        ) as client:
            response = await client.get(url)
    except httpx.HTTPError as exc:
        raise FeedError(f"Lex.uz feed unreachable: {exc}") from exc
    if response.url.host not in ("lex.uz", "www.lex.uz"):
        raise FeedError(f"Feed redirected away from Lex.uz: {response.url}")
    if response.status_code != 200:
        raise FeedError(f"Lex.uz feed answered HTTP {response.status_code}")
    if len(response.content) > MAX_FEED_BYTES:
        raise FeedError("Lex.uz feed is unexpectedly large")
    return response.content


def items_in_period(items: Sequence[LawUpdate], start: datetime, end: datetime) -> list[LawUpdate]:
    """Documents published after ``start`` and up to ``end``, newest first, without repeats."""
    seen: set[str] = set()
    chosen: list[LawUpdate] = []
    for item in sorted(items, key=lambda i: i.published_at, reverse=True):
        if start < item.published_at <= end and item.url not in seen:
            seen.add(item.url)
            chosen.append(item)
    return chosen


# ---------------------------------------------------------------- text


_TEXTS: dict[str, dict[str, str]] = {
    "uz": {
        "head": "📜 <b>Haftalik qonunchilik yangiliklari</b>",
        "period": "{start} – {end} kunlari Lex.uz'da e'lon qilingan hujjatlar:",
        "more": "…va yana {n} ta hujjat.",
        "all": "Barcha yangi hujjatlar",
        "legend": "🆕 yangi hujjat · ✏️ boshqa hujjatga o'zgartirish yoki uni bekor qilish",
        "source": (
            "Manba: Lex.uz — Qonunchilik ma'lumotlari milliy bazasi. Hujjat nomini bosib, "
            "rasmiy matnini o'qing."
        ),
        "off": "🔕 Qonun yangiliklarini o'chirish",
    },
    "ru": {
        "head": "📜 <b>Новое в законодательстве за неделю</b>",
        "period": "Документы, опубликованные на Lex.uz {start} – {end}:",
        "more": "…и ещё документов: {n}.",
        "all": "Все новые документы",
        "legend": "🆕 новый документ · ✏️ изменение или отмена другого документа",
        "source": (
            "Источник: Lex.uz — Национальная база данных законодательства. Нажмите на название, "
            "чтобы прочитать официальный текст."
        ),
        "off": "🔕 Отключить новости законодательства",
    },
}


def _lang(lang: str) -> str:
    return "ru" if lang == "ru" else "uz"


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "…"


def local_day(moment: datetime) -> str:
    """dd.mm.yyyy in Tashkent time."""
    aware = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
    return aware.astimezone(TASHKENT_TZ).strftime("%d.%m.%Y")


def format_item(index: int, item: LawUpdate) -> str:
    mark = "✏️" if item.is_amendment else "🆕"
    href = html.escape(item.url, quote=True)
    title = html.escape(_truncate(item.title, TITLE_MAX_CHARS), quote=False)
    line = f'{index}. {mark} <a href="{href}">{title}</a>'
    if item.details:
        line += f"\n<i>{html.escape(_truncate(item.details, DETAILS_MAX_CHARS), quote=False)}</i>"
    return line


def format_digest(
    lang: str, items: Sequence[LawUpdate], period_start: datetime, period_end: datetime, max_items: int
) -> str:
    """Telegram HTML text of the digest; always under Telegram's 4096-character limit."""
    t = _TEXTS[_lang(lang)]
    # The period's first day is the day after the previous digest's cut-off moment.
    first_day = local_day(period_start + timedelta(seconds=1))
    head = [t["head"], t["period"].format(start=first_day, end=local_day(period_end)), ""]
    all_link = f'🔗 <a href="{ALL_NEWS_URLS[_lang(lang)]}">{t["all"]}</a>'
    tail_base = ["", t["legend"], t["source"]]

    body: list[str] = []
    used = len("\n".join(head)) + len("\n".join([*tail_base, all_link])) + 60
    shown = 0
    for item in items[: max(1, max_items)]:
        block = format_item(shown + 1, item)
        if used + len(block) + 2 > TEXT_BUDGET:
            break
        body.append(block)
        used += len(block) + 2
        shown += 1

    lines = head + ["\n\n".join(body)]
    rest = len(items) - shown
    if rest > 0:
        lines += ["", t["more"].format(n=rest)]
    lines += ["", all_link, *tail_base[1:]]
    text = "\n".join(lines)
    return text[:TELEGRAM_TEXT_LIMIT]


def digest_keyboard(lang: str) -> InlineKeyboardMarkup:
    """One-tap opt-out under every digest."""
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=_TEXTS[_lang(lang)]["off"], callback_data=OFF_CALLBACK)]]
    )


# ---------------------------------------------------------------- settings


async def get_config(session: AsyncSession) -> LawDigestConfig:
    """The single settings row, created switched off when missing."""
    row = (
        await session.execute(select(LawDigestConfig).order_by(LawDigestConfig.id).limit(1))
    ).scalar_one_or_none()
    if row is None:
        row = LawDigestConfig()
        session.add(row)
        await session.commit()
        await session.refresh(row)
    return row


async def update_config(
    session: AsyncSession,
    *,
    enabled: bool | None = None,
    weekday: int | None = None,
    hour: int | None = None,
    minute: int | None = None,
    max_items: int | None = None,
) -> LawDigestConfig:
    """Change the settings; values out of range raise ValueError."""
    if weekday is not None and not 0 <= weekday <= 6:
        raise ValueError("weekday 0..6 bo'lishi kerak")
    if hour is not None and not 0 <= hour <= 23:
        raise ValueError("hour 0..23 bo'lishi kerak")
    if minute is not None and not 0 <= minute <= 59:
        raise ValueError("minute 0..59 bo'lishi kerak")
    if max_items is not None and not MIN_ITEMS <= max_items <= MAX_ITEMS:
        raise ValueError(f"max_items {MIN_ITEMS}..{MAX_ITEMS} bo'lishi kerak")
    row = await get_config(session)
    for key, value in {
        "enabled": enabled,
        "weekday": weekday,
        "hour": hour,
        "minute": minute,
        "max_items": max_items,
    }.items():
        if value is not None:
            setattr(row, key, value)
    await session.commit()
    await session.refresh(row)
    logger.info(
        "Law digest settings: enabled=%s weekday=%s %02d:%02d max_items=%s",
        row.enabled, row.weekday, row.hour, row.minute, row.max_items,
    )
    return row


async def is_opted_out(session: AsyncSession, user_id: int) -> bool:
    return await session.get(LawUpdateOptOut, user_id) is not None


async def set_subscribed(session: AsyncSession, user_id: int, subscribed: bool) -> bool:
    """Turn the digest on or off for one user; returns the new state."""
    row = await session.get(LawUpdateOptOut, user_id)
    if subscribed and row is not None:
        await session.delete(row)
    elif not subscribed and row is None:
        session.add(LawUpdateOptOut(user_id=user_id))
    await session.commit()
    return subscribed


# ---------------------------------------------------------------- schedule


def week_slot(config: LawDigestConfig, now: datetime) -> datetime:
    """This ISO week's send moment (UTC) for the configured Tashkent weekday and time."""
    local = now.astimezone(TASHKENT_TZ)
    monday = (local - timedelta(days=local.weekday())).date()
    slot_day = monday + timedelta(days=config.weekday)
    slot = datetime(slot_day.year, slot_day.month, slot_day.day, config.hour, config.minute, tzinfo=TASHKENT_TZ)
    return slot.astimezone(UTC)


def week_key(slot: datetime) -> str:
    iso = slot.astimezone(TASHKENT_TZ).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


async def _previous_period_end(session: AsyncSession, lang: str, before_key: str) -> datetime | None:
    value = (
        await session.execute(
            select(func.max(LawDigest.period_end)).where(
                LawDigest.language == lang, LawDigest.week_key < before_key
            )
        )
    ).scalar()
    return _aware(value) if value is not None else None


async def build_digest(
    session: AsyncSession, lang: str, slot: datetime, max_items: int, fetch: FetchFunc = fetch_feed
) -> LawDigest:
    """Fetch the feed and store this week's digest (status sending, or empty if nothing new)."""
    key = week_key(slot)
    previous_end = await _previous_period_end(session, lang, key)
    start = max(previous_end or slot - PERIOD, slot - PERIOD)
    items = items_in_period(parse_feed(await fetch(FEED_URLS[lang])), start, slot)
    digest = LawDigest(
        week_key=key,
        language=lang,
        period_start=start,
        period_end=slot,
        item_count=len(items),
        text=format_digest(lang, items, start, slot, max_items) if items else "",
        status=DIGEST_SENDING if items else DIGEST_EMPTY,
        finished_at=None if items else datetime.now(UTC),
    )
    session.add(digest)
    await session.commit()
    await session.refresh(digest)
    logger.info("Law digest %s/%s built: %d documents", key, lang, len(items))
    return digest


async def preview(
    session: AsyncSession, lang: str, now: datetime | None = None, fetch: FetchFunc = fetch_feed
) -> tuple[str, int]:
    """The digest as it would look now for the last 7 days; nothing is stored or sent."""
    config = await get_config(session)
    end = now or datetime.now(UTC)
    start = end - PERIOD
    items = items_in_period(parse_feed(await fetch(FEED_URLS[_lang(lang)])), start, end)
    return format_digest(_lang(lang), items, start, end, config.max_items), len(items)


# ---------------------------------------------------------------- broadcast


async def due_recipients(session: AsyncSession, digest: LawDigest, after_id: int, limit: int) -> list[User]:
    """Next batch of users for this digest: Telegram users in its language whose newest answer
    to the terms of use is "accepted", who did not turn the digest off, did not block the bot and
    have no outcome recorded for this digest yet."""
    newest = aliased(UserConsent)
    newest_id = (
        select(func.max(newest.id))
        .where(newest.user_id == UserConsent.user_id)
        .correlate(UserConsent)
        .scalar_subquery()
    )
    accepted = exists().where(
        UserConsent.user_id == User.id,
        UserConsent.id == newest_id,
        UserConsent.action == CONSENT_ACCEPTED,
    )
    opted_out = exists().where(LawUpdateOptOut.user_id == User.id)
    blocked = exists().where(PushSetting.user_id == User.id, PushSetting.is_blocked.is_(True))
    handled = exists().where(LawDigestDelivery.digest_id == digest.id, LawDigestDelivery.user_id == User.id)
    language = User.language == "ru" if digest.language == "ru" else User.language != "ru"
    res = await session.execute(
        select(User)
        .where(
            User.platform == "telegram",
            User.telegram_id > 0,
            User.id > after_id,
            language,
            accepted,
            ~opted_out,
            ~blocked,
            ~handled,
        )
        .order_by(User.id)
        .limit(limit)
    )
    return list(res.scalars().all())


_GONE_MARKERS = ("chat not found", "user is deactivated", "bot was blocked", "user not found")


async def _send_one(send: SendFunc, user: User, text: str, kb: InlineKeyboardMarkup) -> str:
    for _ in range(MAX_RETRY_AFTER_ATTEMPTS):
        try:
            await send(user.telegram_id, text, kb)
            return DELIVERY_SENT
        except TelegramRetryAfter as exc:
            logger.warning("Law digest: Telegram asked to wait %ss", exc.retry_after)
            await _sleep(exc.retry_after + 1)
        except TelegramForbiddenError:
            return DELIVERY_BLOCKED
        except TelegramBadRequest as exc:
            if any(marker in str(exc).lower() for marker in _GONE_MARKERS):
                return DELIVERY_BLOCKED
            logger.warning("Law digest to user %d refused: %s", user.id, exc)
            return DELIVERY_FAILED
        except Exception as exc:  # noqa: BLE001 - one failed recipient must not stop the broadcast
            logger.warning("Law digest to user %d failed: %s", user.id, exc)
            return DELIVERY_FAILED
    return DELIVERY_FAILED


async def broadcast(session: AsyncSession, digest: LawDigest, send: SendFunc) -> LawDigest:
    """Send the digest to every due user, recording each outcome; safe to call again."""
    kb = digest_keyboard(digest.language)
    after_id = 0
    while True:
        batch = await due_recipients(session, digest, after_id, RECIPIENT_BATCH)
        if not batch:
            break
        for user in batch:
            after_id = user.id
            outcome = await _send_one(send, user, digest.text, kb)
            session.add(LawDigestDelivery(digest_id=digest.id, user_id=user.id, status=outcome))
            if outcome == DELIVERY_SENT:
                digest.sent_count += 1
            elif outcome == DELIVERY_BLOCKED:
                digest.blocked_count += 1
                await push_service.mark_blocked(session, user.id)
            else:
                digest.failed_count += 1
            await session.commit()
            await _sleep(SEND_INTERVAL_SECONDS)
    digest.status = DIGEST_SENT
    digest.finished_at = datetime.now(UTC)
    await session.commit()
    logger.info(
        "Law digest %s/%s done: sent %d, blocked %d, failed %d",
        digest.week_key, digest.language, digest.sent_count, digest.blocked_count, digest.failed_count,
    )
    return digest


async def run_weekly_digest(
    session: AsyncSession, send: SendFunc, now: datetime | None = None, fetch: FetchFunc = fetch_feed
) -> list[LawDigest]:
    """Scheduler entry point, called every few minutes. Builds and sends this week's digest once
    its time has come, resumes an unfinished one, and does nothing while switched off."""
    if _broadcast_lock.locked():
        return []
    async with _broadcast_lock:
        config = await get_config(session)
        if not config.enabled:
            return []
        now = now or datetime.now(UTC)
        slot = week_slot(config, now)
        key = week_key(slot)
        done: list[LawDigest] = []
        for lang in LANGS:
            digest = (
                await session.execute(
                    select(LawDigest).where(LawDigest.week_key == key, LawDigest.language == lang)
                )
            ).scalar_one_or_none()
            if digest is None:
                if not slot <= now < slot + START_GRACE:
                    continue
                try:
                    digest = await build_digest(session, lang, slot, config.max_items, fetch)
                except FeedError as exc:
                    logger.warning("Law digest %s/%s: feed not read, will retry: %s", key, lang, exc)
                    continue
                except IntegrityError:
                    await session.rollback()
                    continue
            if digest.status == DIGEST_SENDING:
                done.append(await broadcast(session, digest, send))
        return done


async def recent_digests(session: AsyncSession, limit: int = 20) -> list[LawDigest]:
    res = await session.execute(select(LawDigest).order_by(LawDigest.id.desc()).limit(limit))
    return list(res.scalars().all())
