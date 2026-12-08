"""Tests for Jobish (F8): posting, prepayment ban, moderation, search, contact consent, complaints."""

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot.handlers.public import jobs as handler
from app.db.base import Base
from app.db.models.jobs import (
    CONTACT_ACCEPTED,
    CONTACT_DECLINED,
    KIND_RESUME,
    KIND_VACANCY,
    POST_ACTIVE,
    POST_CLOSED,
    POST_PENDING,
    POST_REJECTED,
    JobPost,
)
from app.db.models.user import User
from app.services import job_service as js

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


async def _user(session: AsyncSession, tg: int, phone: str | None = "+998900000000") -> User:
    user = User(telegram_id=tg, full_name=f"U{tg}", phone_number=phone)
    session.add(user)
    await session.commit()
    return user


def _draft(kind: str = KIND_VACANCY, **kw: str) -> js.PostDraft:
    values = {
        "title": "Sotuvchi",
        "field": "Savdo",
        "region": "Samarqand",
        "salary": "5 mln so'm",
        "description": "Do'konga tajribali sotuvchi kerak, ish vaqti 9:00-18:00.",
    }
    values.update(kw)
    return js.PostDraft(kind=kind, **values)


async def _active_post(session: AsyncSession, owner: User, **kw: str) -> JobPost:
    post = await js.create_post(session, owner, _draft(**kw))
    assert isinstance(post, JobPost)
    return await js.moderate(session, post, True, "mod")


def _callback(data: str, from_id: int = 1) -> MagicMock:
    cb = MagicMock()
    cb.data = data
    cb.answer = AsyncMock()
    cb.from_user = MagicMock(id=from_id, full_name="Moderator")
    cb.message = MagicMock(spec=Message)
    cb.message.answer = AsyncMock()
    cb.message.edit_text = AsyncMock()
    cb.message.edit_reply_markup = AsyncMock()
    cb.message.text = "card"
    cb.message.html_text = "card"
    return cb


# ---------------------------------------------------------------- service


@pytest.mark.parametrize(
    "text",
    [
        "Ishga kirish uchun oldindan to'lov 200 ming",
        "Garov puli 1 mln",
        "Ro'yxatdan o'tish puli bor",
        "Нужна предоплата за оформление",
        "hujjat puli 100 ming",
    ],
)
def test_prepayment_detected(text: str) -> None:
    assert js.asks_prepayment(text)


@pytest.mark.parametrize("text", ["Oylik 5 mln, har oy to'lanadi", "Tushlik bepul", "Зарплата 2 раза в месяц"])
def test_normal_text_not_flagged(text: str) -> None:
    assert not js.asks_prepayment(text)


def test_clean_line_collapses_whitespace() -> None:
    assert js.clean_line("  Bosh   \n buxgalter  ", 120) == "Bosh buxgalter"
    assert js.clean_line("x" * 200, 60) == "x" * 60


async def test_create_post_goes_to_moderation(session: AsyncSession) -> None:
    owner = await _user(session, 1)
    post = await js.create_post(session, owner, _draft())
    assert isinstance(post, JobPost)
    assert post.status == POST_PENDING


async def test_create_post_refuses_prepayment(session: AsyncSession) -> None:
    owner = await _user(session, 1)
    assert await js.create_post(session, owner, _draft(description="Ishga olish uchun garov puli 500 ming kerak bo'ladi")) == "prepay"


async def test_open_post_limit(session: AsyncSession) -> None:
    owner = await _user(session, 1)
    for _ in range(js.MAX_OPEN_POSTS):
        assert isinstance(await js.create_post(session, owner, _draft()), JobPost)
    assert await js.create_post(session, owner, _draft()) == "limit"
    first = (await js.my_posts(session, owner))[-1]
    assert await js.close_post(session, owner, first.id)
    assert isinstance(await js.create_post(session, owner, _draft()), JobPost)


async def test_search_shows_only_active_foreign_posts_with_filters(session: AsyncSession) -> None:
    owner = await _user(session, 1)
    viewer = await _user(session, 2)
    await _active_post(session, owner, region="Samarqand", field="Savdo")
    await _active_post(session, owner, region="Buxoro", field="Ta'lim")
    pending = await js.create_post(session, owner, _draft())
    assert isinstance(pending, JobPost)

    post, total = await js.search(session, KIND_VACANCY, viewer.id)
    assert total == 2 and post is not None
    _, total = await js.search(session, KIND_VACANCY, viewer.id, region="Samarqand")
    assert total == 1
    _, total = await js.search(session, KIND_VACANCY, viewer.id, field="Ta'lim")
    assert total == 1
    _, total = await js.search(session, KIND_RESUME, viewer.id)
    assert total == 0
    # the owner does not see their own posts
    _, total = await js.search(session, KIND_VACANCY, owner.id)
    assert total == 0
    post, _ = await js.search(session, KIND_VACANCY, viewer.id, offset=5)
    assert post is None


async def test_moderate_reject_keeps_reason(session: AsyncSession) -> None:
    owner = await _user(session, 1)
    post = await js.create_post(session, owner, _draft())
    assert isinstance(post, JobPost)
    await js.moderate(session, post, False, "mod", "Ma'lumot to'liq emas")
    assert post.status == POST_REJECTED and post.reject_reason == "Ma'lumot to'liq emas"
    assert "Sabab" in js.format_post(post, with_status=True)


async def test_contact_request_flow(session: AsyncSession) -> None:
    owner = await _user(session, 1)
    seeker = await _user(session, 2)
    post = await _active_post(session, owner)

    assert (await js.request_contact(session, owner, post.id))[0] == "own"
    code, request = await js.request_contact(session, seeker, post.id)
    assert code == "ok" and request is not None
    assert (await js.request_contact(session, seeker, post.id))[0] == "exists"

    # only the owner can answer
    assert await js.answer_contact(session, seeker, request.id, True) is None
    result = await js.answer_contact(session, owner, request.id, True)
    assert result is not None and result[0].status == CONTACT_ACCEPTED
    # answered once only
    assert await js.answer_contact(session, owner, request.id, False) is None


async def test_contact_decline_and_closed_post(session: AsyncSession) -> None:
    owner = await _user(session, 1)
    seeker = await _user(session, 2)
    post = await _active_post(session, owner)
    _, request = await js.request_contact(session, seeker, post.id)
    assert request is not None
    result = await js.answer_contact(session, owner, request.id, False)
    assert result is not None and result[0].status == CONTACT_DECLINED

    await js.close_post(session, owner, post.id)
    assert post.status == POST_CLOSED
    other = await _user(session, 3)
    assert (await js.request_contact(session, other, post.id))[0] == "not_found"


async def test_complaints_send_post_back_to_moderation(session: AsyncSession) -> None:
    owner = await _user(session, 1)
    post = await _active_post(session, owner)
    reporters = [await _user(session, tg) for tg in (2, 3, 4)]

    assert await js.complain(session, owner, post.id, "fake") is None  # not on own post
    assert await js.complain(session, reporters[0], post.id, "fake") == 1
    assert await js.complain(session, reporters[0], post.id, "rude") is None  # once per user
    assert await js.complain(session, reporters[1], post.id, "bogus") is None  # unknown reason
    assert await js.complain(session, reporters[1], post.id, "rude") == 2
    assert post.status == POST_ACTIVE
    assert await js.complain(session, reporters[2], post.id, "other") == 3
    assert post.status == POST_PENDING


async def test_prepay_complaint_hides_post_at_once(session: AsyncSession) -> None:
    owner = await _user(session, 1)
    reporter = await _user(session, 2)
    post = await _active_post(session, owner)
    assert await js.complain(session, reporter, post.id, "prepay") == 1
    assert post.status == POST_PENDING


def test_format_post_escapes_html() -> None:
    post = JobPost(
        owner_user_id=1,
        kind=KIND_RESUME,
        title="<b>Hacker</b>",
        field="IT va texnologiya",
        region="Masofaviy",
        salary="kelishiladi",
        description="a & b",
    )
    text = js.format_post(post)
    assert "&lt;b&gt;Hacker&lt;/b&gt;" in text and "a &amp; b" in text
    assert "Kutilayotgan maosh" in text


# ---------------------------------------------------------------- handlers


async def test_submit_sends_post_to_moderators(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = await _user(session, 1)
    monkeypatch.setattr(handler, "staff_chat_ids", AsyncMock(return_value=[999]))
    state = AsyncMock()
    draft = _draft()
    state.get_data.return_value = {
        "kind": draft.kind,
        "title": draft.title,
        "field": draft.field,
        "region": draft.region,
        "salary": draft.salary,
        "description": draft.description,
    }
    bot = MagicMock()
    bot.send_message = AsyncMock()
    cb = _callback("job:submit", from_id=1)

    await handler.cb_submit(cb, state, session, bot, user=owner)

    state.clear.assert_awaited()
    assert bot.send_message.await_args is not None
    assert bot.send_message.await_args.args[0] == 999
    posts = await js.my_posts(session, owner)
    assert len(posts) == 1 and posts[0].status == POST_PENDING


async def test_moderation_requires_staff(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = await _user(session, 1)
    post = await js.create_post(session, owner, _draft())
    assert isinstance(post, JobPost)
    monkeypatch.setattr(handler, "is_staff", AsyncMock(return_value=False))
    bot = MagicMock()
    bot.send_message = AsyncMock()
    cb = _callback(f"job:mod:ok:{post.id}", from_id=5)

    await handler.cb_moderate(cb, session, bot)

    assert post.status == POST_PENDING
    bot.send_message.assert_not_awaited()


async def test_approve_notifies_owner(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = await _user(session, 1)
    post = await js.create_post(session, owner, _draft())
    assert isinstance(post, JobPost)
    monkeypatch.setattr(handler, "is_staff", AsyncMock(return_value=True))
    bot = MagicMock()
    bot.send_message = AsyncMock()

    await handler.cb_moderate(_callback(f"job:mod:ok:{post.id}", from_id=5), session, bot)

    assert post.status == POST_ACTIVE
    assert bot.send_message.await_args is not None
    assert bot.send_message.await_args.args[0] == owner.telegram_id
    assert "tasdiqlandi" in bot.send_message.await_args.args[1]


async def test_reject_with_reason_notifies_owner(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = await _user(session, 1)
    post = await js.create_post(session, owner, _draft())
    assert isinstance(post, JobPost)
    monkeypatch.setattr(handler, "is_staff", AsyncMock(return_value=True))
    bot = MagicMock()
    bot.send_message = AsyncMock()

    await handler.cb_reject(_callback(f"job:rej:{post.id}:incomplete", from_id=5), session, bot)

    assert post.status == POST_REJECTED
    assert bot.send_message.await_args is not None
    assert "rad etildi" in bot.send_message.await_args.args[1]


async def test_contact_accept_reveals_both_phones(session: AsyncSession) -> None:
    owner = await _user(session, 1, phone="+998901111111")
    seeker = await _user(session, 2, phone="+998902222222")
    post = await _active_post(session, owner)
    bot = MagicMock()
    bot.send_message = AsyncMock()

    await handler.cb_contact(_callback(f"job:c:{post.id}", from_id=2), session, bot, user=seeker)
    assert bot.send_message.await_args is not None
    owner_notice = bot.send_message.await_args.args[1]
    assert "+998902222222" not in owner_notice  # phone stays hidden until the owner agrees

    _, request = await js.request_contact(session, seeker, post.id)
    assert request is not None
    bot.send_message.reset_mock()
    await handler.cb_contact_answer(_callback(f"job:ca:{request.id}", from_id=1), session, bot, user=owner)

    sent = {call.args[0]: call.args[1] for call in bot.send_message.await_args_list}
    assert "+998902222222" in sent[owner.telegram_id]
    assert "+998901111111" in sent[seeker.telegram_id]


async def test_contact_without_phone_asks_for_it(session: AsyncSession) -> None:
    owner = await _user(session, 1)
    seeker = await _user(session, 2, phone=None)
    post = await _active_post(session, owner)
    bot = MagicMock()
    bot.send_message = AsyncMock()
    cb = _callback(f"job:c:{post.id}", from_id=2)

    await handler.cb_contact(cb, session, bot, user=seeker)

    cb.message.answer.assert_awaited()
    bot.send_message.assert_not_awaited()
    assert (await js.request_contact(session, seeker, post.id))[0] == "ok"  # nothing was recorded before
