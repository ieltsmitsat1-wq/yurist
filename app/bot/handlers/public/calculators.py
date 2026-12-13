"""«🧮 Kalkulyatorlar»: legal calculators built only on norms checked on lex.uz (2026-12-13).

Oila kodeksi (lex.uz/docs/-104720):
- 99-modda: aliment for minor children is 1/4 of income for 1 child, 1/3 for 2, 1/2 for 3+;
  per child not less than 26.5% of the minimum wage.
- 102-modda: with irregular income, income in kind or no official wage the court may set a
  fixed monthly sum instead of a share.
- 140-modda: arrears for a period the payer did not work are counted on the national average wage.
- 141-modda: the court may release from arrears for illness or another valid reason.
- 146-modda: the amount may be changed when either party's situation changes.
- 142-modda, 2-qism: when arrears arose through the payer's fault, a penalty of 0.1% of the
  unpaid sum for each day of delay.
- 139-modda: arrears are collected for at most the last three years, unless the payer's fault
  kept them from being collected.
Fuqarolik kodeksi (lex.uz/docs/-111189):
- 150-modda: the general limitation period is three years.
- 154-modda: it runs from the day the person learned, or should have learned, of the breach.
"""

import re
from datetime import date, datetime
from fractions import Fraction

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.menu_sections import MENU_CALC
from app.bot.states import CalculatorStates
from app.db.models.user import User
from app.services.push_service import TASHKENT_TZ

router = Router(name="calculators_router")
router.message.filter(F.chat.type == "private")

ALIMENT_LAW_URL = "https://lex.uz/docs/-104720"
CIVIL_CODE_URL = "https://lex.uz/docs/-111189"
MAX_CHILDREN_BUTTON = 6
# shortcut: hardcoded minimum wage (1 360 000 so'm, gov.uz, in force since mid-2026); update when the decree changes.
MIN_WAGE = 1_360_000
ALIMENT_MIN_SHARE = Fraction(265, 1000)  # 26.5% of the minimum wage per child
PENALTY_PER_DAY = Fraction(1, 1000)  # 0.1% of the unpaid sum per day
CLAIM_PERIOD_YEARS = 3
MAX_PENALTY_DAYS = 20 * 365  # input sanity bound only: art. 139 lets fault-caused arrears run past 3 years

TEXTS: dict[str, dict[str, str]] = {
    "menu": {
        "uz": "🧮 <b>Huquqiy kalkulyatorlar</b>\n\nKalkulyatorni tanlang:",
        "ru": "🧮 <b>Правовые калькуляторы</b>\n\nВыберите калькулятор:",
    },
    "btn_aliment": {"uz": "👶 Aliment (voyaga yetmagan bolalar)", "ru": "👶 Алименты (несовершеннолетние дети)"},
    "btn_penalty": {"uz": "⏰ Aliment qarzi uchun penya", "ru": "⏰ Неустойка за долг по алиментам"},
    "btn_claim": {"uz": "📅 Da'vo muddati (3 yil)", "ru": "📅 Срок исковой давности (3 года)"},
    "children": {"uz": "Nechta bola uchun aliment undiriladi?", "ru": "На сколько детей взыскиваются алименты?"},
    "employment": {
        "uz": "Aliment to'lovchi rasman ishlaydimi (doimiy, rasmiy daromadi bormi)?",
        "ru": "Плательщик официально работает (есть постоянный официальный доход)?",
    },
    "btn_works": {"uz": "💼 Ha, rasman ishlaydi", "ru": "💼 Да, официально работает"},
    "btn_no_work": {
        "uz": "🚫 Ishlamaydi / daromadi norasmiy",
        "ru": "🚫 Не работает / доход неофициальный",
    },
    "income_informal": {
        "uz": (
            "To'lovchining taxminiy oylik daromadini bilsangiz, so'mda yozing, masalan: <code>4000000</code>\n"
            "Bilmasangiz, pastdagi tugmani bosing."
        ),
        "ru": (
            "Если знаете примерный месячный доход плательщика, укажите его в сумах, например: <code>4000000</code>\n"
            "Если не знаете, нажмите кнопку ниже."
        ),
    },
    "btn_unknown_income": {"uz": "🤷 Bilmayman", "ru": "🤷 Не знаю"},
    "result_no_work": {
        "uz": (
            "👶 <b>Aliment hisobi — ishlamaydigan yoki rasmiy daromadsiz to'lovchi</b>\n\n"
            "Bolalar soni: {children}\n"
            "{estimate}"
            "Qonuniy minimum: har bir bola uchun {min_per_child}\n"
            "Oyiga kamida: <b>{min_total}</b>\n\n"
            "• Rasmiy daromad bo'lmasa, sud alimentni har oyda to'lanadigan <b>qat'iy summada</b> "
            "belgilashi mumkin; bunda taraflarning moddiy va oilaviy ahvoli hisobga olinadi.\n"
            "• Har bir bola uchun aliment eng kam ish haqining ({min_wage}) 26,5 foizidan kam bo'lmasligi kerak.\n"
            "• To'lovchi ishlamagan davr uchun qarz O'zbekistondagi o'rtacha oylik ish haqi bo'yicha hisoblanadi.\n"
            "• Kasallik yoki boshqa uzrli sabab bo'lsa, sud qarzdan to'la yoki qisman ozod qilishi mumkin.\n"
            "• To'lovchi ishga kirsa yoki ahvol o'zgarsa, miqdorni sud orqali o'zgartirish mumkin.\n\n"
            '📖 Asos: <a href="{url}">Oila kodeksi, 99, 102, 140, 141, 146-moddalar</a>\n'
            "<i>ℹ️ Bu taxminiy hisob, yuridik xulosa emas.</i>"
        ),
        "ru": (
            "👶 <b>Расчёт алиментов — плательщик не работает или нет официального дохода</b>\n\n"
            "Детей: {children}\n"
            "{estimate}"
            "Законный минимум: на каждого ребёнка {min_per_child}\n"
            "В месяц не меньше: <b>{min_total}</b>\n\n"
            "• Если официального дохода нет, суд может назначить алименты в <b>твёрдой денежной сумме</b>, "
            "выплачиваемой ежемесячно, с учётом материального и семейного положения сторон.\n"
            "• На каждого ребёнка не меньше 26,5% минимального размера оплаты труда ({min_wage}).\n"
            "• Долг за период, когда плательщик не работал, считается по средней месячной зарплате в Узбекистане.\n"
            "• При болезни или другой уважительной причине суд может полностью или частично освободить от долга.\n"
            "• Если плательщик устроится на работу или положение изменится, размер можно изменить через суд.\n\n"
            '📖 Основание: <a href="{url}">Семейный кодекс, статьи 99, 102, 140, 141, 146</a>\n'
            "<i>ℹ️ Это ориентировочный расчёт, а не юридическое заключение.</i>"
        ),
    },
    "estimate": {
        "uz": "Taxminiy daromad: {income}\nUlush bo'yicha mo'ljal ({share}): <b>{total}</b>\n",
        "ru": "Примерный доход: {income}\nОриентир по доле ({share}): <b>{total}</b>\n",
    },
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
            "Har bir bola uchun: {per_child}\n"
            "{warning}\n"
            "• Sud taraflarning moddiy va oilaviy ahvolini hisobga olib bu miqdorni kamaytirishi "
            "yoki ko'paytirishi mumkin.\n"
            "• Har bir bola uchun aliment eng kam ish haqining 26,5 foizidan kam bo'lmasligi kerak: "
            "hozir {min_per_child} (eng kam ish haqi {min_wage}).\n"
            "• Daromad o'zgaruvchan yoki qisman natura shaklida bo'lsa, sud qat'iy summa belgilashi mumkin.\n"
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
            "На каждого ребёнка: {per_child}\n"
            "{warning}\n"
            "• Суд может уменьшить или увеличить сумму с учётом материального и семейного "
            "положения сторон.\n"
            "• На каждого ребёнка не меньше 26,5% минимального размера оплаты труда: "
            "сейчас {min_per_child} (МРОТ {min_wage}).\n"
            "• Если доход непостоянный или частично в натуральной форме, суд может назначить твёрдую сумму.\n"
            "• Родители могут определить размер по соглашению.\n\n"
            '📖 Основание: <a href="{url}">Семейный кодекс, статья 99</a>\n'
            "<i>ℹ️ Это ориентировочный расчёт, а не юридическое заключение.</i>"
        ),
    },
    "below_min": {
        "uz": "⚠️ Bu qonuniy minimumdan kam: oyiga kamida <b>{min_total}</b> bo'lishi kerak.\n",
        "ru": "⚠️ Это меньше законного минимума: в месяц не меньше <b>{min_total}</b>.\n",
    },
    "penalty_debt": {
        "uz": "To'lanmay qolgan aliment summasi qancha (so'mda)? Masalan: <code>3000000</code>",
        "ru": "Какова сумма неуплаченных алиментов (в сумах)? Например: <code>3000000</code>",
    },
    "penalty_days": {
        "uz": "To'lov necha kun kechiktirilgan? Faqat raqam yozing, masalan: <code>90</code>",
        "ru": "На сколько дней просрочена оплата? Только число, например: <code>90</code>",
    },
    "bad_days": {
        "uz": "Kunlar sonini 1 dan {max} gacha raqam bilan yozing, masalan: <code>90</code>",
        "ru": "Укажите число дней от 1 до {max}, например: <code>90</code>",
    },
    "penalty_result": {
        "uz": (
            "⏰ <b>Aliment qarzi uchun penya</b>\n\n"
            "Qarz: {debt}\n"
            "Kechikish: {days} kun\n"
            "Stavka: har bir kun uchun 0,1%\n\n"
            "Penya: <b>{penalty}</b>\n"
            "Qarz va penya jami: <b>{total}</b>\n\n"
            "• Penya qarz to'lovchining aybi bilan yuzaga kelgan bo'lsa undiriladi.\n"
            "• Qarz odatda oxirgi 3 yil uchun undiriladi; to'lovchi aybi bilan undirilmagan bo'lsa — "
            "butun davr uchun.\n"
            "• Penya bilan qoplanmagan zararni ham undirish mumkin.\n\n"
            '📖 Asos: <a href="{url}">Oila kodeksi, 139 va 142-moddalar</a>\n'
            "<i>ℹ️ Bu taxminiy hisob, yuridik xulosa emas.</i>"
        ),
        "ru": (
            "⏰ <b>Неустойка за долг по алиментам</b>\n\n"
            "Долг: {debt}\n"
            "Просрочка: {days} дн.\n"
            "Ставка: 0,1% за каждый день\n\n"
            "Неустойка: <b>{penalty}</b>\n"
            "Долг и неустойка вместе: <b>{total}</b>\n\n"
            "• Неустойка взыскивается, если долг возник по вине плательщика.\n"
            "• Долг обычно взыскивается за последние 3 года; если не взыскан по вине плательщика — "
            "за всё время.\n"
            "• Можно взыскать и убытки, не покрытые неустойкой.\n\n"
            '📖 Основание: <a href="{url}">Семейный кодекс, статьи 139 и 142</a>\n'
            "<i>ℹ️ Это ориентировочный расчёт, а не юридическое заключение.</i>"
        ),
    },
    "claim_date": {
        "uz": (
            "Huquqingiz buzilganini qachon bildingiz (yoki bilishingiz kerak edi)? "
            "Sanani yozing, masalan: <code>15.03.2025</code>"
        ),
        "ru": (
            "Когда вы узнали (или должны были узнать) о нарушении права? "
            "Укажите дату, например: <code>15.03.2025</code>"
        ),
    },
    "bad_date": {
        "uz": "Sanani KK.OO.YYYY ko'rinishida yozing (kelajak sana emas), masalan: <code>15.03.2025</code>",
        "ru": "Укажите дату в виде ДД.ММ.ГГГГ (не в будущем), например: <code>15.03.2025</code>",
    },
    "claim_open": {
        "uz": "✅ Muddat hali o'tmagan: <b>{days} kun</b> qoldi.",
        "ru": "✅ Срок ещё не истёк: осталось <b>{days} дн.</b>",
    },
    "claim_expired": {
        "uz": "❌ Muddat <b>{days} kun</b> oldin o'tgan.",
        "ru": "❌ Срок истёк <b>{days} дн.</b> назад.",
    },
    "claim_result": {
        "uz": (
            "📅 <b>Da'vo muddati</b>\n\n"
            "Boshlanishi: {start}\n"
            "Tugashi: <b>{end}</b>\n"
            "{status}\n\n"
            "• Umumiy da'vo muddati — 3 yil; u huquq buzilganini bilgan kundan boshlanadi.\n"
            "• Ba'zi talablar uchun qonunda boshqa (maxsus) muddat bo'ladi, ba'zi hollarda muddat "
            "to'xtatiladi yoki uziladi — huquqshunos bilan tekshiring.\n"
            "• Aliment undirish uchun muddat cheklanmagan.\n\n"
            '📖 Asos: <a href="{url}">Fuqarolik kodeksi, 150 va 154-moddalar</a>\n'
            "<i>ℹ️ Bu taxminiy hisob, yuridik xulosa emas.</i>"
        ),
        "ru": (
            "📅 <b>Срок исковой давности</b>\n\n"
            "Начало: {start}\n"
            "Окончание: <b>{end}</b>\n"
            "{status}\n\n"
            "• Общий срок исковой давности — 3 года; он начинается со дня, когда лицо узнало о нарушении.\n"
            "• Для некоторых требований закон устанавливает специальные сроки, а иногда срок "
            "приостанавливается или прерывается — уточните у юриста.\n"
            "• На взыскание алиментов срок не распространяется.\n\n"
            '📖 Основание: <a href="{url}">Гражданский кодекс, статьи 150 и 154</a>\n'
            "<i>ℹ️ Это ориентировочный расчёт, а не юридическое заключение.</i>"
        ),
    },
    "btn_lawyer": {"uz": "👤 Huquqshunosga murojaat", "ru": "👤 Обратиться к юристу"},
    "btn_again": {"uz": "🔁 Qayta hisoblash", "ru": "🔁 Посчитать заново"},
    "btn_menu": {"uz": "🧮 Boshqa kalkulyator", "ru": "🧮 Другой калькулятор"},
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


def parse_date(text: str | None, today: date) -> date | None:
    """A past or current date from 'DD.MM.YYYY' (also '/' or '-'); None otherwise."""
    match = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", (text or "").strip())
    if not match:
        return None
    day, month, year = (int(part) for part in match.groups())
    try:
        parsed = date(year, month, day)
    except ValueError:
        return None
    return parsed if parsed <= today else None


def add_years(start: date, years: int) -> date:
    """Same day N years later; 29 February falls back to 28 February."""
    try:
        return start.replace(year=start.year + years)
    except ValueError:
        return start.replace(year=start.year + years, day=28)


def format_som(amount: int, lang: str) -> str:
    return f"{amount:,}".replace(",", " ") + " " + tr("currency", lang)


def _fmt_date(value: date) -> str:
    return value.strftime("%d.%m.%Y")


def aliment_result_text(children: int, income: int, lang: str) -> str:
    share = aliment_share(children)
    total = income * share.numerator // share.denominator
    min_per_child = int(MIN_WAGE * ALIMENT_MIN_SHARE)
    per_child = total // children
    warning = (
        tr("below_min", lang).format(min_total=format_som(min_per_child * children, lang))
        if per_child < min_per_child
        else ""
    )
    return tr("result", lang).format(
        children=children,
        income=format_som(income, lang),
        share=f"{share.numerator}/{share.denominator}",
        total=format_som(total, lang),
        per_child=format_som(per_child, lang),
        warning=warning,
        min_per_child=format_som(min_per_child, lang),
        min_wage=format_som(MIN_WAGE, lang),
        url=ALIMENT_LAW_URL,
    )


def aliment_no_work_text(children: int, income: int | None, lang: str) -> str:
    """Payer without official income: the court sets a fixed sum, never below the art. 99 minimum."""
    share = aliment_share(children)
    min_per_child = int(MIN_WAGE * ALIMENT_MIN_SHARE)
    estimate = (
        tr("estimate", lang).format(
            income=format_som(income, lang),
            share=f"{share.numerator}/{share.denominator}",
            total=format_som(income * share.numerator // share.denominator, lang),
        )
        if income
        else ""
    )
    return tr("result_no_work", lang).format(
        children=children,
        estimate=estimate,
        min_per_child=format_som(min_per_child, lang),
        min_total=format_som(min_per_child * children, lang),
        min_wage=format_som(MIN_WAGE, lang),
        url=ALIMENT_LAW_URL,
    )


def penalty_result_text(debt: int, days: int, lang: str) -> str:
    penalty = int(debt * PENALTY_PER_DAY * days)
    return tr("penalty_result", lang).format(
        debt=format_som(debt, lang),
        days=days,
        penalty=format_som(penalty, lang),
        total=format_som(debt + penalty, lang),
        url=ALIMENT_LAW_URL,
    )


def claim_result_text(start: date, today: date, lang: str) -> str:
    end = add_years(start, CLAIM_PERIOD_YEARS)
    left = (end - today).days
    status = (
        tr("claim_open", lang).format(days=left) if left >= 0 else tr("claim_expired", lang).format(days=-left)
    )
    return tr("claim_result", lang).format(
        start=_fmt_date(start), end=_fmt_date(end), status=status, url=CIVIL_CODE_URL
    )


def _kb(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def menu_kb(lang: str) -> InlineKeyboardMarkup:
    return _kb(
        [
            [InlineKeyboardButton(text=tr(key, lang), callback_data=data)]
            for key, data in (
                ("btn_aliment", "calc:aliment"),
                ("btn_penalty", "calc:penalty"),
                ("btn_claim", "calc:claim"),
            )
        ]
    )


def children_kb() -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(text=str(n), callback_data=f"calc:al:{n}")
        for n in range(1, MAX_CHILDREN_BUTTON + 1)
    ]
    return _kb([buttons])


def employment_kb(lang: str) -> InlineKeyboardMarkup:
    return _kb(
        [
            [InlineKeyboardButton(text=tr("btn_works", lang), callback_data="calc:emp:work")],
            [InlineKeyboardButton(text=tr("btn_no_work", lang), callback_data="calc:emp:none")],
        ]
    )


def unknown_income_kb(lang: str) -> InlineKeyboardMarkup:
    return _kb([[InlineKeyboardButton(text=tr("btn_unknown_income", lang), callback_data="calc:al:unknown")]])


def result_kb(lang: str, again: str = "calc:aliment") -> InlineKeyboardMarkup:
    return _kb(
        [
            [
                InlineKeyboardButton(text=tr("btn_again", lang), callback_data=again),
                InlineKeyboardButton(text=tr("btn_menu", lang), callback_data="calc:menu"),
            ],
            [InlineKeyboardButton(text=tr("btn_lawyer", lang), callback_data="lreq:start")],
        ]
    )


@router.message(Command("kalkulyator"))
@router.message(F.text.in_(set(MENU_CALC.values())))
async def handle_calc_menu(message: Message, state: FSMContext, user: User | None = None) -> None:
    await state.clear()
    lang = _lang(user)
    await message.answer(tr("menu", lang), reply_markup=menu_kb(lang))


@router.callback_query(F.data == "calc:menu")
async def handle_calc_menu_button(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    await state.clear()
    if isinstance(callback.message, Message):
        lang = _lang(user)
        await callback.message.answer(tr("menu", lang), reply_markup=menu_kb(lang))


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
    lang = _lang(user)
    await state.clear()
    await state.set_data({"children": int((callback.data or "").rsplit(":", 1)[1])})
    await callback.message.answer(tr("employment", lang), reply_markup=employment_kb(lang))


@router.callback_query(F.data.in_({"calc:emp:work", "calc:emp:none"}))
async def handle_aliment_employment(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    lang = _lang(user)
    data = await state.get_data()
    if "children" not in data:  # stale button after the state was cleared
        await callback.message.answer(tr("children", lang), reply_markup=children_kb())
        return
    employed = callback.data == "calc:emp:work"
    await state.set_state(CalculatorStates.waiting_aliment_income)
    await state.update_data(employed=employed)
    if employed:
        await callback.message.answer(tr("income", lang))
    else:
        await callback.message.answer(tr("income_informal", lang), reply_markup=unknown_income_kb(lang))


async def _send_no_work_result(message: Message, state: FSMContext, income: int | None, lang: str) -> None:
    children = int((await state.get_data()).get("children") or 1)
    await state.clear()
    await message.answer(
        aliment_no_work_text(children, income, lang), reply_markup=result_kb(lang), disable_web_page_preview=True
    )


@router.callback_query(F.data == "calc:al:unknown")
async def handle_aliment_unknown_income(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    if isinstance(callback.message, Message) and "children" in await state.get_data():
        await _send_no_work_result(callback.message, state, None, _lang(user))


@router.message(CalculatorStates.waiting_aliment_income)
async def handle_aliment_income(message: Message, state: FSMContext, user: User | None = None) -> None:
    lang = _lang(user)
    income = parse_amount(message.text)
    if income is None:
        await message.answer(tr("bad_income", lang))
        return
    data = await state.get_data()
    if not data.get("employed", True):
        await _send_no_work_result(message, state, income, lang)
        return
    children = int(data.get("children") or 1)
    await state.clear()
    await message.answer(
        aliment_result_text(children, income, lang), reply_markup=result_kb(lang), disable_web_page_preview=True
    )


@router.callback_query(F.data == "calc:penalty")
async def handle_penalty_start(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await state.set_state(CalculatorStates.waiting_penalty_debt)
        await callback.message.answer(tr("penalty_debt", _lang(user)))


@router.message(CalculatorStates.waiting_penalty_debt)
async def handle_penalty_debt(message: Message, state: FSMContext, user: User | None = None) -> None:
    lang = _lang(user)
    debt = parse_amount(message.text)
    if debt is None:
        await message.answer(tr("bad_income", lang))
        return
    await state.set_state(CalculatorStates.waiting_penalty_days)
    await state.set_data({"debt": debt})
    await message.answer(tr("penalty_days", lang))


@router.message(CalculatorStates.waiting_penalty_days)
async def handle_penalty_days(message: Message, state: FSMContext, user: User | None = None) -> None:
    lang = _lang(user)
    days = parse_amount(message.text)
    if days is None or days > MAX_PENALTY_DAYS:
        await message.answer(tr("bad_days", lang).format(max=MAX_PENALTY_DAYS))
        return
    debt = int((await state.get_data()).get("debt") or 0)
    await state.clear()
    await message.answer(
        penalty_result_text(debt, days, lang),
        reply_markup=result_kb(lang, "calc:penalty"),
        disable_web_page_preview=True,
    )


@router.callback_query(F.data == "calc:claim")
async def handle_claim_start(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await state.set_state(CalculatorStates.waiting_claim_date)
        await callback.message.answer(tr("claim_date", _lang(user)))


@router.message(CalculatorStates.waiting_claim_date)
async def handle_claim_date(message: Message, state: FSMContext, user: User | None = None) -> None:
    lang = _lang(user)
    today = datetime.now(TASHKENT_TZ).date()
    start = parse_date(message.text, today)
    if start is None:
        await message.answer(tr("bad_date", lang))
        return
    await state.clear()
    await message.answer(
        claim_result_text(start, today, lang),
        reply_markup=result_kb(lang, "calc:claim"),
        disable_web_page_preview=True,
    )
