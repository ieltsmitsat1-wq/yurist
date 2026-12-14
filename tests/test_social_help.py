"""«🤝 Ijtimoiy yordam»: catalogue content, navigation views, handlers and menu wiring."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import Message

from app.bot import menu_sections
from app.bot.handlers.public import social_help as h
from app.bot.handlers.public.commands import BOT_COMMANDS, client_commands, help_text
from app.services import social_help as sh

LANGS = ("uz", "ru")


@pytest.fixture(autouse=True)
def _default_snapshot() -> None:
    menu_sections.apply_snapshot({}, set())


def _all_callbacks(lang: str) -> list[str]:
    """Every callback_data reachable from the home screen."""
    seen: list[str] = []
    queue = ["sh:home"]
    while queue:
        data = queue.pop()
        if data in seen:
            continue
        seen.append(data)
        view = h.view_for(data, lang)
        assert view is not None, data
        for row in view[1].inline_keyboard:
            for button in row:
                if button.callback_data:
                    queue.append(button.callback_data)
    return seen


def test_every_program_is_complete_in_both_languages() -> None:
    assert [g.key for g in sh.GROUPS] == ["women", "youth", "families", "disability", "unemployed"]
    for group in sh.GROUPS:
        assert group.programs
        for lang in LANGS:
            assert group.title[lang] and group.intro[lang]
        for p in group.programs:
            for lang in LANGS:
                assert p.title[lang] and p.who[lang] and p.how[lang]
                assert p.gives[lang] and all(p.gives[lang])
            assert len(p.gives["uz"]) == len(p.gives["ru"]), p.title["uz"]
            assert p.sources, p.title["uz"]
        for src in (*group.sources, *(s for p in group.programs for s in p.sources)):
            assert src.url.startswith(("https://lex.uz/", "https://gov.uz/")), src.url
            for lang in LANGS:
                assert src.label[lang], src.url


def test_every_screen_fits_telegram_limits() -> None:
    for lang in LANGS:
        callbacks = _all_callbacks(lang)
        # home + 2 groups + every program card
        assert len(callbacks) == 1 + len(sh.GROUPS) + sum(len(g.programs) for g in sh.GROUPS)
        for data in callbacks:
            assert len(data.encode()) <= 64
            text, kb = h.view_for(data, lang) or ("", None)
            assert len(text) < 4096, data
            assert kb is not None


def test_program_card_has_source_link_date_and_back_button() -> None:
    text, kb = h.program_view(0, 1, "uz") or ("", None)
    assert kb is not None
    assert "Tazyiq va zo'ravonlikdan himoya" in text
    assert "1146" in text and "102" in text
    assert sh.CHECKED_ON in text
    assert "💬 Yuridik savol berish" in text
    # every source is listed as a link in the text and has its own button
    assert "📎 <b>Manbalar:</b>" in text
    assert '1. <a href="https://lex.uz/docs/-4494709">' in text
    assert '2. <a href="https://gov.uz/oz/advice/589/document/2348">' in text
    assert [b.url for b in kb.inline_keyboard[0]] == [
        "https://lex.uz/docs/-4494709",
        "https://gov.uz/oz/advice/589/document/2348",
    ]
    assert kb.inline_keyboard[-1][0].callback_data == "sh:g:0"


def test_every_card_lists_all_its_sources() -> None:
    for gi, group in enumerate(sh.GROUPS):
        for pi, p in enumerate(group.programs):
            text, kb = h.program_view(gi, pi, "uz") or ("", None)
            assert kb is not None
            urls = [b.url for row in kb.inline_keyboard for b in row if b.url]
            assert urls == [s.url for s in p.sources]
            for n, src in enumerate(p.sources, start=1):
                assert f'{n}. <a href="{src.url}">' in text


def test_group_with_sources_shows_them() -> None:
    gi = [g.key for g in sh.GROUPS].index("families")
    text, _ = h.group_view(gi, "ru") or ("", None)
    assert "📎 <b>Источники:</b>" in text
    assert '<a href="https://lex.uz/docs/-7952180">' in text


def test_program_card_escapes_html() -> None:
    text, _ = h.program_view(1, 0, "ru") or ("", None)
    assert "<b>Соцпомощь по «Тетради молодёжи»</b>" in text
    assert "&lt;" not in text  # no raw "<" in the content that had to be escaped
    assert "БРВ" in text


@pytest.mark.parametrize("data", ["sh:g:9", "sh:p:0:99", "sh:p:x:1", "sh:zzz", "sh:home:1", "other:home"])
def test_unknown_or_out_of_range_callbacks(data: str) -> None:
    assert h.view_for(data, "uz") is None


@pytest.mark.asyncio
async def test_menu_button_opens_home_in_users_language() -> None:
    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    await h.handle_social_help_menu(message, user=SimpleNamespace(language="ru"))
    text = message.answer.await_args.args[0]
    kb = message.answer.await_args.kwargs["reply_markup"]
    assert text.startswith("🤝 <b>Социальная помощь</b>")
    assert [row[0].text for row in kb.inline_keyboard] == [g.title["ru"] for g in sh.GROUPS]
    assert len(kb.inline_keyboard) == 5


@pytest.mark.asyncio
async def test_callback_edits_message_in_place() -> None:
    message = MagicMock(spec=Message)
    message.edit_text = AsyncMock()
    callback = SimpleNamespace(data="sh:g:1", message=message, answer=AsyncMock())
    await h.cb_social_help(callback, user=None)  # type: ignore[arg-type]
    callback.answer.assert_awaited_once_with()
    text = message.edit_text.await_args.args[0]
    assert "Yoshlar uchun" in text


@pytest.mark.asyncio
async def test_stale_callback_alerts_and_returns_home() -> None:
    message = MagicMock(spec=Message)
    message.edit_text = AsyncMock()
    callback = SimpleNamespace(data="sh:p:7:7", message=message, answer=AsyncMock())
    await h.cb_social_help(callback, user=None)  # type: ignore[arg-type]
    assert callback.answer.await_args.kwargs == {"show_alert": True}
    assert message.edit_text.await_args.args[0].startswith("🤝 <b>Ijtimoiy yordam</b>")


def test_section_is_off_for_clients_by_default_and_visible_to_team() -> None:
    section = menu_sections.SECTIONS_BY_KEY["social_help"]
    assert section.default_enabled is False
    assert menu_sections.section_for_text("🤝 Ijtimoiy yordam") is section
    assert menu_sections.section_for_text("/ijtimoiy") is section
    assert "ijtimoiy" not in [c for c, _ in client_commands("uz")]
    assert "Ijtimoiy yordam" not in help_text("uz")

    menu_sections.apply_snapshot({"social_help": True}, set())
    assert "ijtimoiy" in [c for c, _ in client_commands("ru")]
    assert "Ijtimoiy yordam" in help_text("uz")
    assert all("ijtimoiy" in [c for c, _ in BOT_COMMANDS[lang]] for lang in LANGS)
