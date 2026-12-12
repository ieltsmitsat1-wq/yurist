"""«🧮 Kalkulyatorlar»: aliment share (Oila kodeksi 99-modda), amount parsing and the flow."""

from fractions import Fraction
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message

from app.bot import menu_sections
from app.bot.handlers.public import calculators as calc


@pytest.mark.parametrize(("children", "share"), [(1, Fraction(1, 4)), (2, Fraction(1, 3)), (3, Fraction(1, 2)), (6, Fraction(1, 2))])
def test_aliment_share_follows_article_99(children: int, share: Fraction) -> None:
    assert calc.aliment_share(children) == share


def test_aliment_share_rejects_zero_children() -> None:
    with pytest.raises(ValueError):
        calc.aliment_share(0)


@pytest.mark.parametrize(
    ("text", "amount"),
    [("6000000", 6_000_000), ("6 000 000", 6_000_000), ("6.000.000", 6_000_000), ("0", None), ("5,5 mln", None), ("", None), (None, None)],
)
def test_parse_amount(text: str | None, amount: int | None) -> None:
    assert calc.parse_amount(text) == amount


def test_aliment_result_text_amounts() -> None:
    text = calc.aliment_result_text(2, 6_000_000, "uz")
    assert "1/3" in text
    assert "2 000 000 so'm" in text  # total
    assert "1 000 000 so'm" in text  # per child
    assert "26,5 foizidan" in text
    assert calc.ALIMENT_LAW_URL in text


async def test_aliment_flow_children_then_income() -> None:
    state = FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=10, user_id=10))
    user = MagicMock(language="ru")
    callback = MagicMock()
    callback.data = "calc:al:1"
    callback.answer = AsyncMock()
    callback.message = MagicMock(spec=Message)
    callback.message.answer = AsyncMock()
    await calc.handle_aliment_children(callback, state, user=user)
    assert await state.get_state() == calc.CalculatorStates.waiting_aliment_income.state

    bad = MagicMock(text="много")
    bad.answer = AsyncMock()
    await calc.handle_aliment_income(bad, state, user=user)
    assert await state.get_state() is not None

    good = MagicMock(text="4 000 000")
    good.answer = AsyncMock()
    await calc.handle_aliment_income(good, state, user=user)
    assert "1 000 000 сум" in good.answer.call_args[0][0]
    assert await state.get_state() is None


def test_calc_section_is_off_for_clients_by_default() -> None:
    menu_sections.apply_snapshot({}, set())
    assert menu_sections.is_open_to_clients("calc") is False
