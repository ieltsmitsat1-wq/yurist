"""«🧮 Kalkulyatorlar»: aliment share (Oila kodeksi 99-modda), amount parsing and the flow."""

from datetime import date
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
    callback.data = "calc:emp:work"
    await calc.handle_aliment_employment(callback, state, user=user)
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


def _callback(data: str) -> MagicMock:
    callback = MagicMock()
    callback.data = data
    callback.answer = AsyncMock()
    callback.message = MagicMock(spec=Message)
    callback.message.answer = AsyncMock()
    return callback


async def test_aliment_no_work_flow_with_and_without_income() -> None:
    state = FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=12, user_id=12))
    await calc.handle_aliment_children(_callback("calc:al:2"), state, user=None)
    await calc.handle_aliment_employment(_callback("calc:emp:none"), state, user=None)
    income = MagicMock(text="3000000")
    income.answer = AsyncMock()
    await calc.handle_aliment_income(income, state, user=None)
    text = income.answer.call_args[0][0]
    assert "1 000 000 so'm" in text  # 1/3 of the stated informal income
    assert "720 800 so'm" in text  # 2 x 360 400 minimum
    assert "qat'iy summada" in text
    assert await state.get_state() is None

    await calc.handle_aliment_children(_callback("calc:al:1"), state, user=None)
    await calc.handle_aliment_employment(_callback("calc:emp:none"), state, user=None)
    unknown = _callback("calc:al:unknown")
    await calc.handle_aliment_unknown_income(unknown, state, user=None)
    text = unknown.message.answer.call_args[0][0]
    assert "360 400 so'm" in text
    assert "Taxminiy daromad" not in text


async def test_employment_button_without_children_restarts() -> None:
    state = FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=13, user_id=13))
    callback = _callback("calc:emp:work")
    await calc.handle_aliment_employment(callback, state, user=None)
    assert await state.get_state() is None
    assert callback.message.answer.call_args[0][0] == calc.tr("children", "uz")


def test_aliment_below_minimum_warns() -> None:
    # 1 child, 1 000 000 income -> 250 000 per child, below 26.5% of 1 360 000 = 360 400
    text = calc.aliment_result_text(1, 1_000_000, "uz")
    assert "360 400 so'm" in text
    assert "⚠️" in text
    assert "⚠️" not in calc.aliment_result_text(1, 6_000_000, "uz")


def test_penalty_is_one_tenth_percent_per_day() -> None:
    text = calc.penalty_result_text(3_000_000, 90, "uz")
    assert "270 000 so'm" in text  # 3 000 000 * 0.1% * 90
    assert "3 270 000 so'm" in text


@pytest.mark.parametrize(
    ("text", "expected"),
    [("15.03.2025", date(2025, 3, 15)), ("1/2/2024", date(2024, 2, 1)), ("31.02.2025", None), ("01.01.2030", None), ("vchera", None)],
)
def test_parse_date(text: str, expected: date | None) -> None:
    assert calc.parse_date(text, date(2026, 12, 13)) == expected


def test_claim_period_open_and_expired() -> None:
    today = date(2026, 12, 13)
    open_text = calc.claim_result_text(date(2025, 3, 15), today, "uz")
    assert "15.03.2028" in open_text
    assert "458 kun</b> qoldi" in open_text
    assert "o'tgan" in calc.claim_result_text(date(2023, 12, 1), today, "uz")
    assert calc.add_years(date(2024, 2, 29), 3) == date(2027, 2, 28)


async def test_penalty_flow_debt_then_days() -> None:
    state = FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=11, user_id=11))
    await state.set_state(calc.CalculatorStates.waiting_penalty_debt)
    debt = MagicMock(text="1 000 000")
    debt.answer = AsyncMock()
    await calc.handle_penalty_debt(debt, state, user=None)
    assert await state.get_state() == calc.CalculatorStates.waiting_penalty_days.state

    days = MagicMock(text="10")
    days.answer = AsyncMock()
    await calc.handle_penalty_days(days, state, user=None)
    assert "10 000 so'm" in days.answer.call_args[0][0]
    assert await state.get_state() is None


def test_calc_section_is_off_for_clients_by_default() -> None:
    menu_sections.apply_snapshot({}, set())
    assert menu_sections.is_open_to_clients("calc") is False
