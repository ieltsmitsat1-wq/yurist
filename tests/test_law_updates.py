"""Tests for the weekly Lex.uz law-news digest: feed parsing, text, schedule and broadcast."""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.methods import SendMessage
from aiogram.types import InlineKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models.consent import CONSENT_ACCEPTED, CONSENT_WITHDRAWN, UserConsent
from app.db.models.law_update import (
    DELIVERY_BLOCKED,
    DELIVERY_SENT,
    DIGEST_EMPTY,
    DIGEST_SENDING,
    DIGEST_SENT,
    LawDigest,
    LawDigestDelivery,
)
from app.db.models.push import PushSetting
from app.db.models.user import User
from app.services import law_updates
from app.services.law_updates import FeedError, LawUpdate

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]

# Monday 14.12.2026 11:00 in Tashkent = 06:00 UTC: the default send slot of that week.
SLOT = datetime(2026, 12, 14, 6, 0, tzinfo=UTC)

# Shaped like the Lex.uz feed: BOM, CDATA descriptions, relative links, one date per batch.
UZ_FEED = """﻿<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/">
<channel>
<title>Qonunchilikdagi yangiliklar lex.uz</title>
<item>
<title>Oʻzbekiston Respublikasining ayrim qonun hujjatlariga oʻzgartirish va qoʻshimchalar kiritish toʻgʻrisida</title>
<guid isPermaLink="false">/uz/docs/-8660353</guid>
<link>/uz/docs/-8660353</link>
<description><![CDATA[O‘zbekiston Respublikasining Qonuni №O‘RQ-1204. Qabul qilingan sana 11.12.2026.]]></description>
<dc:creator>lex.uz</dc:creator>
<pubDate>Fri, 11 Dec 2026 07:56:57 GMT</pubDate>
</item>
<item>
<title>Sog‘liqni saqlash sohasida xususiy sektor ishtirokini kengaytirish chora-tadbirlari to‘g‘risida</title>
<guid isPermaLink="false">/uz/docs/-8661482</guid>
<link>/uz/docs/-8661482</link>
<description><![CDATA[Vazirlar Mahkamasining qarori №676. Qabul qilingan sana 11.12.2026.]]></description>
<pubDate>Fri, 11 Dec 2026 07:56:57 GMT</pubDate>
</item>
<item>
<title>Bu hujjat keyingi haftaga tegishli</title>
<link>/uz/docs/9000001</link>
<description><![CDATA[Keyin.]]></description>
<pubDate>Mon, 14 Dec 2026 07:56:57 GMT</pubDate>
</item>
<item>
<title>Bu hujjat o‘tgan oyga tegishli</title>
<link>/uz/docs/8000001</link>
<pubDate>Mon, 30 Nov 2026 07:56:57 GMT</pubDate>
</item>
<item>
<title>Begona havola</title>
<link>https://example.com/phish</link>
<pubDate>Fri, 11 Dec 2026 07:56:57 GMT</pubDate>
</item>
</channel>
</rss>
""".encode()

RU_FEED = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Новое в законодательстве lex.uz</title>
<item>
<title>О внесении изменений в постановление Кабинета Министров</title>
<link>/ru/docs/8657830</link>
<description><![CDATA[Приказ. № рег. 3986. Дата принятия 10.12.2026.]]></description>
<pubDate>Thu, 10 Dec 2026 07:57:24 GMT</pubDate>
</item>
</channel></rss>
""".encode()

EMPTY_FEED = b'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title></channel></rss>'


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(law_updates, "_sleep", fake_sleep)
    return waits


def feeds(uz: bytes = UZ_FEED, ru: bytes = RU_FEED) -> law_updates.FetchFunc:
    async def fetch(url: str) -> bytes:
        return ru if "/ru/" in url else uz

    return fetch


class Outbox:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str, InlineKeyboardMarkup]] = []
        self.blocked: set[int] = set()
        self.gone: set[int] = set()
        self.rate_limit_once: set[int] = set()

    async def __call__(self, chat_id: int, text: str, kb: InlineKeyboardMarkup) -> object:
        method = SendMessage(chat_id=chat_id, text=text)
        if chat_id in self.blocked:
            raise TelegramForbiddenError(method=method, message="Forbidden: bot was blocked by the user")
        if chat_id in self.gone:
            raise TelegramBadRequest(method=method, message="Bad Request: chat not found")
        if chat_id in self.rate_limit_once:
            self.rate_limit_once.discard(chat_id)
            raise TelegramRetryAfter(method=method, message="Too Many Requests", retry_after=3)
        self.sent.append((chat_id, text, kb))
        return object()

    def chats(self) -> list[int]:
        return [chat for chat, _, _ in self.sent]


async def add_user(
    session: AsyncSession, tg: int, lang: str = "uz", consent: str | None = CONSENT_ACCEPTED
) -> User:
    user = User(telegram_id=tg, full_name=f"U{tg}", language=lang)
    session.add(user)
    await session.commit()
    if consent is not None:
        session.add(
            UserConsent(user_id=user.id, telegram_id=tg, terms_version="2026-12-14", action=consent, language=lang)
        )
        await session.commit()
    return user


async def enable(session: AsyncSession, **kw: int) -> None:
    await law_updates.update_config(session, enabled=True, **kw)


# ---------------------------------------------------------------- feed


def test_parse_feed_reads_lexuz_items_and_drops_foreign_links() -> None:
    items = law_updates.parse_feed(UZ_FEED)
    urls = [i.url for i in items]
    assert "https://lex.uz/uz/docs/-8660353" in urls
    assert "https://lex.uz/uz/docs/-8661482" in urls
    assert not any("example.com" in u for u in urls)
    law = next(i for i in items if i.url.endswith("-8660353"))
    assert law.details.startswith("O‘zbekiston Respublikasining Qonuni №O‘RQ-1204")
    assert law.published_at == datetime(2026, 12, 11, 7, 56, 57, tzinfo=UTC)
    assert law.is_amendment is True
    assert next(i for i in items if i.url.endswith("-8661482")).is_amendment is False


def test_parse_feed_does_not_resolve_external_entities() -> None:
    evil = b"""<?xml version="1.0"?>
<!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/passwd">]>
<rss version="2.0"><channel><title>t</title>
<item><title>A &x; B</title><link>/uz/docs/1</link><pubDate>Fri, 11 Dec 2026 07:56:57 GMT</pubDate></item>
</channel></rss>"""
    for item in law_updates.parse_feed(evil):
        assert "root:" not in item.title


def test_parse_feed_rejects_garbage() -> None:
    with pytest.raises(FeedError):
        law_updates.parse_feed(b"<html>not a feed")


def test_amendment_detection_in_three_scripts() -> None:
    assert law_updates.is_amendment("Qarorga o'zgartirishlar kiritish to'g'risida")
    assert law_updates.is_amendment("Ayrim qarorlarni o‘z kuchini yo‘qotgan deb topish haqida")
    assert law_updates.is_amendment("Қарорга ўзгартириш киритиш тўғрисида")
    assert law_updates.is_amendment("О внесении дополнений в Закон")
    assert not law_updates.is_amendment("Hayot daraxti ordenini ta'sis etish to'g'risida")


async def test_fetch_feed_refuses_other_hosts() -> None:
    with pytest.raises(FeedError):
        await law_updates.fetch_feed("https://example.com/rss")


# ---------------------------------------------------------------- text


def _item(n: int, title: str = "Hujjat", amendment: bool = False) -> LawUpdate:
    return LawUpdate(
        title=f"{title} {n}",
        details=f"Vazirlar Mahkamasining qarori №{n}.",
        url=f"https://lex.uz/uz/docs/{n}",
        published_at=SLOT - timedelta(days=1),
        is_amendment=amendment,
    )


def test_format_digest_escapes_and_links() -> None:
    items = [_item(1, "<b>Soliq</b> & yig'im", amendment=True), _item(2)]
    text = law_updates.format_digest("uz", items, SLOT - timedelta(days=7), SLOT, 10)
    assert "&lt;b&gt;Soliq&lt;/b&gt; &amp; yig'im 1" in text
    assert '<a href="https://lex.uz/uz/docs/1">' in text
    assert "1. ✏️" in text and "2. 🆕" in text
    assert "07.12.2026 – 14.12.2026" in text
    assert "https://lex.uz/uz/search/unique" in text
    assert "yana" not in text


def test_format_digest_stays_under_telegram_limit_and_counts_the_rest() -> None:
    items = [_item(n, "Juda uzun nom " * 30) for n in range(40)]
    text = law_updates.format_digest("uz", items, SLOT - timedelta(days=7), SLOT, 20)
    assert len(text) <= law_updates.TELEGRAM_TEXT_LIMIT
    assert "…va yana" in text


def test_format_digest_respects_max_items_and_russian() -> None:
    items = [_item(n) for n in range(8)]
    text = law_updates.format_digest("ru", items, SLOT - timedelta(days=7), SLOT, 3)
    assert "\n3. " in text and "\n4. " not in text
    assert "и ещё документов: 5" in text
    assert "https://lex.uz/ru/search/unique" in text


# ---------------------------------------------------------------- settings


async def test_config_is_off_by_default_and_validated(session: AsyncSession) -> None:
    config = await law_updates.get_config(session)
    assert config.enabled is False
    with pytest.raises(ValueError):
        await law_updates.update_config(session, weekday=7)
    with pytest.raises(ValueError):
        await law_updates.update_config(session, max_items=50)
    config = await law_updates.update_config(session, enabled=True, weekday=4, hour=9, minute=30)
    assert (config.enabled, config.weekday, config.hour, config.minute) == (True, 4, 9, 30)


def test_week_slot_uses_tashkent_time() -> None:
    config = law_updates.LawDigestConfig(weekday=4, hour=9, minute=30)
    slot = law_updates.week_slot(config, SLOT)
    assert slot == datetime(2026, 12, 18, 4, 30, tzinfo=UTC)  # Friday 09:30 Tashkent
    assert law_updates.week_key(slot) == "2026-W51"


# ---------------------------------------------------------------- broadcast


async def test_nothing_happens_while_switched_off(session: AsyncSession) -> None:
    await add_user(session, 101)

    async def no_fetch(url: str) -> bytes:
        raise AssertionError("feed must not be read while the digest is off")

    out = Outbox()
    assert await law_updates.run_weekly_digest(session, out, now=SLOT, fetch=no_fetch) == []
    assert out.sent == []


async def test_nothing_before_the_slot_or_long_after_it(session: AsyncSession) -> None:
    await add_user(session, 101)
    await enable(session)
    out = Outbox()
    await law_updates.run_weekly_digest(session, out, now=SLOT - timedelta(minutes=5), fetch=feeds())
    await law_updates.run_weekly_digest(session, out, now=SLOT + timedelta(hours=30), fetch=feeds())
    assert out.sent == []
    assert (await session.execute(select(LawDigest))).scalars().all() == []


async def test_weekly_digest_reaches_the_right_users_once(session: AsyncSession) -> None:
    uz = await add_user(session, 101)
    ru = await add_user(session, 102, lang="ru")
    await add_user(session, 103, consent=None)  # never accepted the terms
    withdrawn = await add_user(session, 104)
    session.add(
        UserConsent(
            user_id=withdrawn.id, telegram_id=104, terms_version="2026-12-14", action=CONSENT_WITHDRAWN, language="uz"
        )
    )
    opted_out = await add_user(session, 105)
    await law_updates.set_subscribed(session, opted_out.id, subscribed=False)
    blocked_before = await add_user(session, 106)
    session.add(PushSetting(user_id=blocked_before.id, is_blocked=True))
    await session.commit()
    await enable(session)

    out = Outbox()
    digests = await law_updates.run_weekly_digest(session, out, now=SLOT + timedelta(minutes=3), fetch=feeds())

    assert sorted(out.chats()) == [101, 102]
    uz_text = next(text for chat, text, _ in out.sent if chat == 101)
    ru_text = next(text for chat, text, _ in out.sent if chat == 102)
    assert "-8660353" in uz_text and "-8661482" in uz_text
    assert "9000001" not in uz_text and "8000001" not in uz_text and "example.com" not in uz_text
    assert "8657830" in ru_text and "Новое в законодательстве" in ru_text
    kb = out.sent[0][2]
    assert kb.inline_keyboard[0][0].callback_data == law_updates.OFF_CALLBACK
    assert {d.language: d.status for d in digests} == {"uz": DIGEST_SENT, "ru": DIGEST_SENT}
    assert {d.language: d.sent_count for d in digests} == {"uz": 1, "ru": 1}
    assert uz.id and ru.id

    again = Outbox()
    await law_updates.run_weekly_digest(session, again, now=SLOT + timedelta(minutes=13), fetch=feeds())
    assert again.sent == []


async def test_blocked_and_deleted_users_are_recorded_and_skipped_later(session: AsyncSession) -> None:
    blocked = await add_user(session, 201)
    gone = await add_user(session, 202)
    await add_user(session, 203)
    await enable(session)
    out = Outbox()
    out.blocked.add(201)
    out.gone.add(202)

    [uz_digest, _ru] = await law_updates.run_weekly_digest(session, out, now=SLOT, fetch=feeds())

    assert out.chats() == [203]
    assert (uz_digest.sent_count, uz_digest.blocked_count, uz_digest.failed_count) == (1, 2, 0)
    rows = (await session.execute(select(LawDigestDelivery))).scalars().all()
    assert {r.user_id: r.status for r in rows}[blocked.id] == DELIVERY_BLOCKED
    flags = (await session.execute(select(PushSetting.user_id, PushSetting.is_blocked))).all()
    assert {uid for uid, is_blocked in flags if is_blocked} == {blocked.id, gone.id}


async def test_rate_limit_waits_and_retries(session: AsyncSession, no_sleep: list[float]) -> None:
    await add_user(session, 301)
    await enable(session)
    out = Outbox()
    out.rate_limit_once.add(301)
    await law_updates.run_weekly_digest(session, out, now=SLOT, fetch=feeds())
    assert out.chats() == [301]
    assert 4 in no_sleep  # retry_after 3 + 1 second margin


async def test_unfinished_broadcast_resumes_without_repeats(session: AsyncSession) -> None:
    first = await add_user(session, 401)
    await add_user(session, 402)
    await enable(session)
    digest = await law_updates.build_digest(session, "uz", SLOT, 10, feeds())
    session.add(LawDigestDelivery(digest_id=digest.id, user_id=first.id, status=DELIVERY_SENT))
    await session.commit()
    assert digest.status == DIGEST_SENDING

    out = Outbox()
    await law_updates.run_weekly_digest(session, out, now=SLOT + timedelta(days=3), fetch=feeds())
    assert out.chats() == [402]


async def test_quiet_week_sends_nothing(session: AsyncSession) -> None:
    await add_user(session, 501)
    await enable(session)
    out = Outbox()
    digests = await law_updates.run_weekly_digest(
        session, out, now=SLOT, fetch=feeds(uz=EMPTY_FEED, ru=EMPTY_FEED)
    )
    assert digests == [] and out.sent == []
    stored = (await session.execute(select(LawDigest))).scalars().all()
    assert {d.status for d in stored} == {DIGEST_EMPTY}


async def test_feed_failure_is_retried_on_the_next_run(session: AsyncSession) -> None:
    await add_user(session, 601)
    await enable(session)

    async def down(url: str) -> bytes:
        raise FeedError("timeout")

    out = Outbox()
    await law_updates.run_weekly_digest(session, out, now=SLOT, fetch=down)
    assert (await session.execute(select(LawDigest))).scalars().all() == []
    await law_updates.run_weekly_digest(session, out, now=SLOT + timedelta(minutes=10), fetch=feeds())
    assert out.chats() == [601]


async def test_next_week_starts_where_the_last_digest_ended(session: AsyncSession) -> None:
    await enable(session)
    first = await law_updates.build_digest(session, "uz", SLOT, 10, feeds())
    nxt = await law_updates.build_digest(session, "uz", SLOT + timedelta(days=7), 10, feeds())
    assert law_updates._aware(nxt.period_start) == law_updates._aware(first.period_end)
    # The Monday item published after last week's slot now belongs to this week.
    assert "9000001" in nxt.text and "-8660353" not in nxt.text


async def test_user_can_switch_the_digest_off_and_on(session: AsyncSession) -> None:
    user = await add_user(session, 701)
    assert await law_updates.is_opted_out(session, user.id) is False
    await law_updates.set_subscribed(session, user.id, subscribed=False)
    assert await law_updates.is_opted_out(session, user.id) is True
    await law_updates.set_subscribed(session, user.id, subscribed=True)
    assert await law_updates.is_opted_out(session, user.id) is False


async def test_preview_stores_and_sends_nothing(session: AsyncSession) -> None:
    text, count = await law_updates.preview(session, "uz", now=SLOT, fetch=feeds())
    assert count == 2 and "-8660353" in text
    assert (await session.execute(select(LawDigest))).scalars().all() == []
