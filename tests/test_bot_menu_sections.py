"""Admin-switchable main-menu sections: storage, client menu, gate middleware and command menu."""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from aiogram.types import Chat, Message
from aiogram.types import User as TgUser
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.bot import menu_sections
from app.bot.handlers.public.commands import client_commands, help_text
from app.bot.keyboards.keyboards import main_menu_kb
from app.bot.middlewares.menu_gate_middleware import MenuGateMiddleware
from app.core.config import settings
from app.db.base import Base
from app.db.models.bot_menu import BotMenuSection
from app.db.models.system_access import SystemAccess
from app.db.models.user import User
from app.services.bot_menu_service import BotMenuService

engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [
    Base.metadata.tables[name]
    for name in (BotMenuSection.__tablename__, SystemAccess.__tablename__, User.__tablename__)
]


@pytest.fixture(autouse=True)
def default_snapshot() -> Iterator[None]:
    """Each test starts and ends with the release defaults and no team members."""
    menu_sections.apply_snapshot({}, set())
    yield
    menu_sections.apply_snapshot({}, set())


@pytest.fixture
async def session(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncSession]:
    monkeypatch.setattr(settings, "LAWYER_TELEGRAM_ID", None)
    monkeypatch.setattr(settings, "ADMIN_TELEGRAM_IDS", "")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


def _visible_texts(lang: str = "uz") -> list[str]:
    return [b.text for row in main_menu_kb(lang).keyboard for b in row]


def _message(text: str, user_id: int = 10) -> Message:
    return Message(
        message_id=1,
        date=datetime(2026, 1, 1, tzinfo=UTC),
        chat=Chat(id=user_id, type="private"),
        from_user=TgUser(id=user_id, is_bot=False, first_name="Ali"),
        text=text,
    )


async def _run_gate(message: Message, data: dict[str, Any]) -> tuple[AsyncMock, AsyncMock]:
    handler = AsyncMock(return_value="handled")
    with patch.object(Message, "answer", new_callable=AsyncMock) as answer:
        await MenuGateMiddleware()(handler, message, data)
    return handler, answer


def test_release_defaults_client_menu() -> None:
    assert _visible_texts() == [
        "💬 Yuridik savol berish",
        "📝 Hujjat tayyorlash",
        "💼 Xizmatlar va Narxlar",
        "🗂 Mening hujjatlarim",
        "📞 Ishonch telefon raqamlari",
        "👥 Taklif qilish (+1 savol)",
        "⚖️ Sudlar",
    ]


def test_team_member_sees_every_section() -> None:
    token = menu_sections.viewer_is_team.set(True)
    try:
        assert len(_visible_texts("ru")) == len(menu_sections.SECTIONS)
    finally:
        menu_sections.viewer_is_team.reset(token)


def test_section_for_text_matches_buttons_and_commands() -> None:
    assert menu_sections.section_for_text("🚦 Jarimalar").key == "fines"  # type: ignore[union-attr]
    assert menu_sections.section_for_text("/jarima@yurist_bot 123").key == "fines"  # type: ignore[union-attr]
    assert menu_sections.section_for_text("/DUEL").key == "quiz"  # type: ignore[union-attr]
    assert menu_sections.section_for_text("/start") is None
    assert menu_sections.section_for_text("salom") is None
    assert menu_sections.section_for_text(None) is None


def test_client_commands_and_help_follow_switches() -> None:
    commands = [c for c, _ in client_commands("uz")]
    assert "hujjat" in commands and "xizmatlar" in commands
    assert not {"jarima", "test", "duel", "mock", "reyting", "murojaat"} & set(commands)
    assert "/jarima" not in help_text("uz") and "/hujjat" in help_text("uz")

    menu_sections.apply_snapshot({"fines": True}, set())
    assert "jarima" in [c for c, _ in client_commands("uz")]


async def test_states_are_stored_and_refresh_the_snapshot(session: AsyncSession) -> None:
    states = await BotMenuService.get_states(session)
    assert states["question"] is True and states["fines"] is False

    session.add(SystemAccess(telegram_id=555, role="admin", name="Admin", is_active=True))
    await session.commit()
    states = await BotMenuService.set_states(session, {"fines": True, "courts": False})
    assert states["fines"] is True and states["courts"] is False
    assert (await BotMenuService.get_states(session))["fines"] is True

    assert menu_sections.is_open_to_clients("fines") is True
    assert "⚖️ Sudlar" not in _visible_texts()
    assert menu_sections.is_team_member(555) is True

    with pytest.raises(ValueError):
        await BotMenuService.set_states(session, {"nope": True})


async def test_gate_blocks_clients_from_closed_sections(session: AsyncSession) -> None:
    handler, answer = await _run_gate(_message("/jarima"), {"session": session})
    handler.assert_not_awaited()
    assert answer.await_args is not None and "tez orada" in answer.await_args.args[0]

    handler, answer = await _run_gate(_message("🎓 Huquqiy testlar"), {"session": session})
    handler.assert_not_awaited()

    handler, answer = await _run_gate(_message("📝 Hujjat tayyorlash"), {"session": session})
    handler.assert_awaited_once()
    answer.assert_not_awaited()

    handler, _ = await _run_gate(_message("Ishdan bo'shatishdi, nima qilay?"), {"session": session})
    handler.assert_awaited_once()


async def test_role_change_takes_effect_in_bot_at_once(session: AsyncSession) -> None:
    """Inbox role change: snapshot, personal command menu and keyboard are updated right away."""
    from app.bot.role_sync import apply_role_change
    from app.services.access_service import AccessService

    await BotMenuService.refresh_snapshot(session)  # the bot loaded its snapshot before the change
    await AccessService.set_telegram_role(session, 900, "admin", "Ali")
    assert menu_sections.is_team_member(900) is False  # stale until the sync runs

    bot = AsyncMock()
    with patch("app.db.session.AsyncSessionLocal", SessionLocal):
        await apply_role_change(bot, 900)

    assert menu_sections.is_team_member(900) is True
    bot.set_my_commands.assert_awaited_once()
    assert any(c.command == "sozlash" for c in bot.set_my_commands.await_args.args[0])
    text = bot.send_message.await_args.args[1]
    keyboard = bot.send_message.await_args.kwargs["reply_markup"]
    assert "Admin" in text
    assert sum(len(row) for row in keyboard.keyboard) == len(menu_sections.SECTIONS)

    await AccessService.set_telegram_role(session, 900, None, "")
    bot = AsyncMock()
    with patch("app.db.session.AsyncSessionLocal", SessionLocal):
        await apply_role_change(bot, 900)
    assert menu_sections.is_team_member(900) is False
    bot.delete_my_commands.assert_awaited_once()
    keyboard = bot.send_message.await_args.kwargs["reply_markup"]
    assert sum(len(row) for row in keyboard.keyboard) == 7


async def test_gate_lets_team_members_in(session: AsyncSession) -> None:
    session.add(SystemAccess(telegram_id=42, role="lawyer", name="Yurist", is_active=True))
    await session.commit()
    await BotMenuService.refresh_snapshot(session)

    seen: list[bool] = []

    async def handler(_event: Any, _data: dict[str, Any]) -> None:
        seen.append(menu_sections.viewer_is_team.get())

    with patch.object(Message, "answer", new_callable=AsyncMock) as answer:
        await MenuGateMiddleware()(handler, _message("/jarima", user_id=42), {"session": session})
    assert seen == [True]
    answer.assert_not_awaited()
    assert menu_sections.viewer_is_team.get() is False
