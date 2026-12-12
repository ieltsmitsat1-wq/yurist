"""«🧮 Kalkulyatorlar»: legal calculators built only on norms checked on lex.uz.

Aliment for minor children — Oila kodeksi, 99-modda (lex.uz/docs/-104720, checked 2026-12-13):
1 child 1/4, 2 children 1/3, 3+ children 1/2 of monthly income; the court may change it;
per child not less than 26.5% of the statutory minimum wage (the wage itself is not hardcoded).
"""

import re
from fractions import Fraction

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.menu_sections import MENU_CALC
from app.bot.states import CalculatorStates
from app.db.models.user import User

router = Router(name="calculators_router")
router.message.filter(F.chat.type == "private")

ALIMENT_LAW_URL = "https://lex.uz/docs/-104720"
MAX_CHILDREN_BUTTON = 6

TEXTS: dict[str, dict[str, str]] = {
    "menu": {
        "uz": "🧮 <b>Huquqiy kalkulyatorlar</b>\n\nKalkulyatorni tanlang:",
        "ru": "🧮 <b>Правовые калькуляторы</b>\n\nВыберите калькулятор:",
    },
    "btn_aliment": {"uz": "👶 Aliment (voyaga yetmagan bolalar)", "ru": "👶 Алименты (несовершеннолетние дети)"},
    "children": {"uz": "Nechta bola uchun aliment undiriladi?", "ru": "На сколько детей взыскиваются алименты?"},
    "income": {
        "uz": "To'lovchining oylik ish haqi va boshqa daromadi qancha (so'mda)? Faqat raqam yozing, masalan: <code>6000000</code>",
        "ru": "Каков ежемесячный заработок и иной доход плательщика (в сумах)? Только число, например: <code>6000000</code>",
    },
    "bad_income": {
        "uz": "Summani faqat raqam bilan yozing, masalan: <code>6000000</code>",
        "ru": "Укажите сумму только цифрами, например: <code>6000000</code>",
    },
    "result": {
        "uz": (
            "👶 <b>Aliment hisobi</b>\n\n"
            "Bolalar soni: {children}\n"
            "Daromad: {income}\n"
            "Ulush: <b>{share}</b>\n\n"
            "Oyiga jami: <b>{total}</b>\n"
            "Har bir bola uchun: {per_child}\n\n"
            "• Sud taraflarning moddiy va oilaviy ahvolini hisobga olib bu miqdorni kamaytirishi "
            "yoki ko'paytirishi mumkin.\n"
            "• Har bir bola uchun aliment eng kam ish haqining 26,5 foizidan kam bo'lmasligi kerak.\n"
            "• Ota-ona o'zaro kelishsa, miqdorni kelishuv bilan belgilash mumkin.\n\n"
            '📖 Asos: <a href="{url}">Oila kodeksi, 99-modda</a>\n'
            "<i>ℹ️ Bu taxminiy hisob, yuridik xulosa emas.</i>"
        ),
        "ru": (
            "👶 <b>Расчёт алиментов</b>\n\n"
            "Детей: {children}\n"
            "Доход: {income}\n"
            "Доля: <b>{share}</b>\n\n"
            "Итого в месяц: <b>{total}</b>\n"
            "На каждого ребёнка: {per_child}\n\n"
            "• Суд может уменьшить или увеличить сумму с учётом материального и семейного "
            "положения сторон.\n"
            "• На каждого ребёнка не меньше 26,5% минимального размера оплаты труда.\n"
            "• Родители могут определить размер по соглашению.\n\n"
            '📖 Основание: <a href="{url}">Семейный кодекс, статья 99</a>\n'
            "<i>ℹ️ Это ориентировочный расчёт, а не юридическое заключение.</i>"
        ),
    },
    "btn_lawyer": {"uz": "👤 Huquqshunosga murojaat", "ru": "👤 Обратиться к юристу"},
    "btn_again": {"uz": "🔁 Qayta hisoblash", "ru": "🔁 Посчитать заново"},
    "currency": {"uz": "so'm", "ru": "сум"},
}


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def tr(key: str, lang: str) -> str:
    return TEXTS[key][lang]


def aliment_share(children: int) -> Fraction:
    """Share of monthly income under Oila kodeksi art. 99, part 1."""
    if children < 1:
        raise ValueError("children must be >= 1")
    return {1: Fraction(1, 4), 2: Fraction(1, 3)}.get(children, Fraction(1, 2))


def parse_amount(text: str | None) -> int | None:
    """A positive sum in som from '6000000', '6 000 000' or '6.000.000'; None otherwise."""
    digits = re.sub(r"[\s.,'’]", "", text or "")
    if not digits.isdigit() or int(digits) <= 0:
        return None
    return int(digits)


def format_som(amount: int, lang: str) -> str:
    return f"{amount:,}".replace(",", " ") + " " + tr("currency", lang)


def aliment_result_text(children: int, income: int, lang: str) -> str:
    share = aliment_share(children)
    total = income * share.numerator // share.denominator
    return tr("result", lang).format(
        children=children,
        income=format_som(income, lang),
        share=f"{share.numerator}/{share.denominator}",
        total=format_som(total, lang),
        per_child=format_som(total // children, lang),
        url=ALIMENT_LAW_URL,
    )


def _kb(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def menu_kb(lang: str) -> InlineKeyboardMarkup:
    return _kb([[InlineKeyboardButton(text=tr("btn_aliment", lang), callback_data="calc:aliment")]])


def children_kb() -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(text=str(n), callback_data=f"calc:al:{n}")
        for n in range(1, MAX_CHILDREN_BUTTON + 1)
    ]
    return _kb([buttons])


def result_kb(lang: str) -> InlineKeyboardMarkup:
    return _kb(
        [
            [InlineKeyboardButton(text=tr("btn_again", lang), callback_data="calc:aliment")],
            [InlineKeyboardButton(text=tr("btn_lawyer", lang), callback_data="lreq:start")],
        ]
    )


@router.message(Command("kalkulyator"))
@router.message(F.text.in_(set(MENU_CALC.values())))
async def handle_calc_menu(message: Message, state: FSMContext, user: User | None = None) -> None:
    await state.clear()
    lang = _lang(user)
    await message.answer(tr("menu", lang), reply_markup=menu_kb(lang))


@router.callback_query(F.data == "calc:aliment")
async def handle_aliment_start(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    await state.clear()
    if isinstance(callback.message, Message):
        await callback.message.answer(tr("children", _lang(user)), reply_markup=children_kb())


@router.callback_query(F.data.regexp(rf"^calc:al:[1-{MAX_CHILDREN_BUTTON}]$"))
async def handle_aliment_children(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    await state.set_state(CalculatorStates.waiting_aliment_income)
    await state.set_data({"children": int((callback.data or "").rsplit(":", 1)[1])})
    await callback.message.answer(tr("income", _lang(user)))


@router.message(CalculatorStates.waiting_aliment_income)
async def handle_aliment_income(message: Message, state: FSMContext, user: User | None = None) -> None:
    lang = _lang(user)
    income = parse_amount(message.text)
    if income is None:
        await message.answer(tr("bad_income", lang))
        return
    children = int((await state.get_data()).get("children") or 1)
    await state.clear()
    await message.answer(
        aliment_result_text(children, income, lang), reply_markup=result_kb(lang), disable_web_page_preview=True
    )
