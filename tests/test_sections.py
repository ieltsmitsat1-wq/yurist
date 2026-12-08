"""Tests for the «Boshqa bo'limlar» main-menu hub."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import Message

from app.bot.handlers.public import sections
from app.bot.keyboards.keyboards import MAIN_MENU_TEXTS, MENU_SECTIONS, main_menu_kb


def test_hub_button_is_a_main_menu_text() -> None:
    # StateResetMiddleware clears any half-finished form when a main-menu text arrives.
    assert set(MENU_SECTIONS.values()) <= MAIN_MENU_TEXTS
    for lang in ("uz", "ru"):
        texts = [button.text for row in main_menu_kb(lang).keyboard for button in row]
        assert MENU_SECTIONS[lang] in texts


@pytest.mark.parametrize("lang", ["uz", "ru"])
async def test_hub_lists_every_section(lang: str) -> None:
    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    user = MagicMock(language=lang)

    await sections.handle_hub(message, user=user)

    markup = message.answer.await_args.kwargs["reply_markup"]
    data = {button.callback_data for row in markup.inline_keyboard for button in row}
    assert data == {
        "sec:fin", "sec:hr", "sec:job", "sec:inv", "sec:tch", "sec:tchp", "sec:uni", "sec:unip", "tax:home",
    }  # fmt: skip


@pytest.mark.parametrize(
    ("key", "module", "func"),
    [
        ("fin", sections.finance, "handle_finance_menu"),
        ("hr", sections.hr, "handle_hr_menu"),
        ("job", sections.jobs, "handle_jobs_menu"),
        ("inv", sections.investor, "handle_investor_menu"),
        ("tch", sections.teacher, "handle_student_menu"),
        ("tchp", sections.teacher, "handle_teacher_panel"),
        ("uni", sections.university, "handle_my_schedule"),
        ("unip", sections.university, "handle_panel"),
    ],
)
async def test_hub_button_opens_section(
    key: str, module: object, func: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = AsyncMock()
    monkeypatch.setattr(module, func, entry)
    callback = MagicMock()
    callback.data = f"sec:{key}"
    callback.answer = AsyncMock()
    callback.message = MagicMock(spec=Message)
    state = AsyncMock()

    await sections.cb_open_section(callback, state, MagicMock(), user=MagicMock())

    entry.assert_awaited_once()
    assert entry.await_args is not None
    assert entry.await_args.args[0] is callback.message
    state.clear.assert_awaited()
