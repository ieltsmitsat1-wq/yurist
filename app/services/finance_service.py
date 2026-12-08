"""Bookkeeping (F9): quick text entries ("taksiga 20 ming"), wallets, monthly / debt / evening reports."""

import html
import logging
import re
import secrets
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.finance import (
    ENTRY_BORROWED,
    ENTRY_BORROWED_REPAID,
    ENTRY_EXPENSE,
    ENTRY_INCOME,
    ENTRY_LENT,
    ENTRY_LENT_RETURNED,
    ENTRY_TYPES,
    WALLET_KINDS,
    WALLET_PERSONAL,
    FinanceEntry,
    FinanceWallet,
    FinanceWalletMember,
)
from app.db.models.user import User
from app.services.push_service import today_tashkent

logger = logging.getLogger(__name__)

MAX_AMOUNT = 10**13  # 10 trillion so'm: anything larger is a typo

CATEGORY_LABELS: dict[str, str] = {
    "oziq_ovqat": "🛒 Oziq-ovqat",
    "transport": "🚕 Transport",
    "kommunal": "💡 Kommunal",
    "uy": "🏠 Uy",
    "bolalar": "🧸 Bolalar",
    "salomatlik": "💊 Salomatlik",
    "kiyim": "👕 Kiyim",
    "aloqa": "📱 Aloqa",
    "talim": "🎓 Ta'lim",
    "dam_olish": "🎉 Dam olish",
    "ijara": "🔑 Ijara",
    "ish_haqi": "💼 Ish haqi",
    "soliq": "🧾 Soliq",
    "tovar": "📦 Tovar xaridi",
    "qarz": "🤝 Qarz",
    "boshqa": "📌 Boshqa",
}

ENTRY_TYPE_LABELS: dict[str, str] = {
    ENTRY_EXPENSE: "Chiqim",
    ENTRY_INCOME: "Kirim",
    ENTRY_LENT: "Qarz berdim",
    ENTRY_BORROWED: "Qarz oldim",
    ENTRY_LENT_RETURNED: "Qarzimni qaytarishdi",
    ENTRY_BORROWED_REPAID: "Qarzimni to'ladim",
}

WALLET_KIND_LABELS: dict[str, str] = {
    "personal": "👤 Shaxsiy",
    "family": "👨‍👩‍👧 Oila",
    "business": "🏪 Biznes",
}

# Checked in order: the first category with a matching keyword wins ("uy ijarasi" -> ijara).
_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ijara", ("ijara", "arenda")),
    ("ish_haqi", ("oylik", "maosh", "ish haqi", "zarplata", "avans")),
    ("soliq", ("soliq",)),
    ("kommunal", ("svet", "elektr", "gaz ", "gazga", "gaz uchun", "suv", "kommunal", "issiqlik", "musor")),
    ("transport", ("taksi", "taxi", "avtobus", "metro", "benzin", "metan", "propan", "yoqilg'i", "yo'l kira")),
    ("salomatlik", ("dori", "apteka", "shifokor", "doktor", "klinika", "kasalxona", "stomatolog")),
    ("talim", ("kurs", "kontrakt", "kitob", "repetitor", "ta'lim", "o'qish", "maktab")),
    ("bolalar", ("bola", "bog'cha", "o'yinchoq", "pampers")),
    ("aloqa", ("telefon", "internet", "paynet", "mobil", "aloqa")),
    ("kiyim", ("kiyim", "poyabzal", "oyoq kiyim", "ko'ylak", "shim", "kurtka")),
    ("dam_olish", ("kino", "sayohat", "restoran", "kafe", "dam olish", "choyxona")),
    ("tovar", ("tovar", "mol ", "optom", "xomashyo")),
    ("oziq_ovqat", ("non", "ovqat", "bozor", "go'sht", "sut", "meva", "sabzavot", "oziq", "produkt", "tushlik")),
    ("uy", ("mebel", "ta'mir", "remont", "uy ")),
)

# Order matters: the specific debt phrases are checked before the generic income words.
_TYPE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (ENTRY_BORROWED_REPAID, ("qarzimni to'ladim", "qarzimni qaytardim", "qarzni qaytardim", "qarzni to'ladim")),
    (ENTRY_LENT_RETURNED, ("qaytarishdi", "qaytarib berdi", "qarzini qaytardi", "qarzni qaytardi")),
    (ENTRY_LENT, ("qarz berdim", "qarzga berdim")),
    (ENTRY_BORROWED, ("qarz oldim", "qarzga oldim")),
    (ENTRY_INCOME, ("kirim", "tushum", "oylik", "maosh", "daromad", "zarplata", "sotdim", "avans", "tushdi")),
)

_MULTIPLIERS: dict[str, int] = {
    "ming": 1_000,
    "k": 1_000,
    "mln": 1_000_000,
    "million": 1_000_000,
    "mlrd": 1_000_000_000,
}
_GROUPED_RE = re.compile(r"\b\d{1,3}(?: \d{3})+\b")
_AMOUNT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(ming|mln|million|mlrd|k)?\b(?:\s*so'?m)?", re.IGNORECASE)


@dataclass(frozen=True)
class ParsedEntry:
    entry_type: str
    amount: int
    category: str
    note: str
    entry_date: date


def _normalize(text: str) -> str:
    for ch in "‘’ʻʼ`´":
        text = text.replace(ch, "'")
    return " ".join(text.lower().split())


def parse_amount(text: str) -> tuple[int, str] | None:
    """First money amount in the text and the text with it removed. "1.5 mln" -> 1 500 000."""
    text = _GROUPED_RE.sub(lambda m: m.group(0).replace(" ", ""), text)
    match = _AMOUNT_RE.search(text)
    if not match:
        return None
    value = float(match.group(1).replace(",", "."))
    unit = (match.group(2) or "").lower()
    amount = round(value * _MULTIPLIERS.get(unit, 1))
    if amount <= 0 or amount > MAX_AMOUNT:
        return None
    rest = (text[: match.start()] + " " + text[match.end() :]).strip()
    return amount, " ".join(rest.split())


def detect_entry_type(text: str) -> str:
    norm = _normalize(text)
    for entry_type, words in _TYPE_KEYWORDS:
        if any(w in norm for w in words):
            return entry_type
    return ENTRY_EXPENSE


def detect_category(text: str, entry_type: str) -> str:
    if entry_type not in (ENTRY_EXPENSE, ENTRY_INCOME):
        return "qarz"
    norm = f" {_normalize(text)} "
    for category, words in _CATEGORY_KEYWORDS:
        if any(w in norm for w in words):
            return category
    return "boshqa"


def parse_quick_entry(text: str, today: date | None = None) -> ParsedEntry | None:
    """Understand free text such as "taksiga 20 ming", "kecha oylik 5 mln", "Aliga qarz berdim 100k"."""
    parsed = parse_amount(_normalize(text))
    if parsed is None:
        return None
    amount, rest = parsed
    day = today or today_tashkent()
    if re.search(r"\bkecha\b", rest):
        day -= timedelta(days=1)
    entry_type = detect_entry_type(rest)
    note = " ".join(text.split())[:255]
    return ParsedEntry(entry_type, amount, detect_category(rest, entry_type), note, day)


def money(amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + " so'm"


# ---------------------------------------------------------------- wallets


def _new_invite_code() -> str:
    return secrets.token_hex(4).upper()


async def _membership(session: AsyncSession, user_id: int, wallet_id: int) -> FinanceWalletMember | None:
    res = await session.execute(
        select(FinanceWalletMember).where(
            FinanceWalletMember.user_id == user_id, FinanceWalletMember.wallet_id == wallet_id
        )
    )
    return res.scalar_one_or_none()


async def _make_current(session: AsyncSession, user_id: int, wallet_id: int) -> None:
    res = await session.execute(select(FinanceWalletMember).where(FinanceWalletMember.user_id == user_id))
    for member in res.scalars().all():
        member.is_current = member.wallet_id == wallet_id


async def create_wallet(session: AsyncSession, user: User, name: str, kind: str = WALLET_PERSONAL) -> FinanceWallet:
    if kind not in WALLET_KINDS:
        raise ValueError(f"Unknown wallet kind: {kind}")
    wallet = FinanceWallet(
        owner_user_id=user.id, name=name.strip()[:100] or "Hamyon", kind=kind, invite_code=_new_invite_code()
    )
    session.add(wallet)
    await session.flush()
    session.add(FinanceWalletMember(wallet_id=wallet.id, user_id=user.id))
    await session.flush()
    await _make_current(session, user.id, wallet.id)
    await session.commit()
    return wallet


async def get_current_wallet(session: AsyncSession, user: User) -> FinanceWallet:
    """The wallet new entries go to; a personal wallet is created on first use."""
    res = await session.execute(
        select(FinanceWallet)
        .join(FinanceWalletMember, FinanceWalletMember.wallet_id == FinanceWallet.id)
        .where(FinanceWalletMember.user_id == user.id)
        .order_by(FinanceWalletMember.is_current.desc(), FinanceWallet.id)
        .limit(1)
    )
    wallet = res.scalar_one_or_none()
    if wallet is None:
        return await create_wallet(session, user, "Shaxsiy", WALLET_PERSONAL)
    return wallet


async def list_wallets(session: AsyncSession, user: User) -> list[tuple[FinanceWallet, bool]]:
    res = await session.execute(
        select(FinanceWallet, FinanceWalletMember.is_current)
        .join(FinanceWalletMember, FinanceWalletMember.wallet_id == FinanceWallet.id)
        .where(FinanceWalletMember.user_id == user.id)
        .order_by(FinanceWallet.id)
    )
    return [(row[0], bool(row[1])) for row in res.all()]


async def switch_wallet(session: AsyncSession, user: User, wallet_id: int) -> FinanceWallet | None:
    if await _membership(session, user.id, wallet_id) is None:
        return None
    await _make_current(session, user.id, wallet_id)
    await session.commit()
    return await session.get(FinanceWallet, wallet_id)


async def join_wallet(session: AsyncSession, user: User, code: str) -> FinanceWallet | None:
    """Join a family/business wallet by its invite code. Personal wallets cannot be joined."""
    res = await session.execute(select(FinanceWallet).where(FinanceWallet.invite_code == code.strip().upper()))
    wallet = res.scalar_one_or_none()
    if wallet is None or wallet.kind == WALLET_PERSONAL:
        return None
    if await _membership(session, user.id, wallet.id) is None:
        session.add(FinanceWalletMember(wallet_id=wallet.id, user_id=user.id))
        await session.flush()
    await _make_current(session, user.id, wallet.id)
    await session.commit()
    return wallet


async def toggle_daily_report(session: AsyncSession, user: User, wallet_id: int) -> bool | None:
    """Flip the 21:00 report for a wallet the user owns. None if not the owner."""
    wallet = await session.get(FinanceWallet, wallet_id)
    if wallet is None or wallet.owner_user_id != user.id:
        return None
    wallet.daily_report = not wallet.daily_report
    await session.commit()
    return wallet.daily_report


# ---------------------------------------------------------------- entries


async def add_entry(session: AsyncSession, user: User, wallet: FinanceWallet, parsed: ParsedEntry) -> FinanceEntry:
    if parsed.entry_type not in ENTRY_TYPES or parsed.category not in CATEGORY_LABELS:
        raise ValueError("Invalid entry type or category")
    entry = FinanceEntry(
        wallet_id=wallet.id,
        author_user_id=user.id,
        entry_type=parsed.entry_type,
        amount=parsed.amount,
        category=parsed.category,
        note=parsed.note or None,
        entry_date=parsed.entry_date,
    )
    session.add(entry)
    await session.commit()
    await session.refresh(entry)
    return entry


async def _editable_entry(session: AsyncSession, user: User, entry_id: int) -> FinanceEntry | None:
    """The author or the wallet owner may change an entry."""
    entry = await session.get(FinanceEntry, entry_id)
    if entry is None:
        return None
    if entry.author_user_id == user.id:
        return entry
    wallet = await session.get(FinanceWallet, entry.wallet_id)
    return entry if wallet is not None and wallet.owner_user_id == user.id else None


async def delete_entry(session: AsyncSession, user: User, entry_id: int) -> bool:
    entry = await _editable_entry(session, user, entry_id)
    if entry is None:
        return False
    await session.delete(entry)
    await session.commit()
    return True


async def set_entry_category(session: AsyncSession, user: User, entry_id: int, category: str) -> FinanceEntry | None:
    if category not in CATEGORY_LABELS:
        return None
    entry = await _editable_entry(session, user, entry_id)
    if entry is None:
        return None
    entry.category = category
    await session.commit()
    return entry


def format_entry(entry: FinanceEntry) -> str:
    sign = "+" if entry.entry_type in (ENTRY_INCOME, ENTRY_BORROWED, ENTRY_LENT_RETURNED) else "−"
    lines = [
        f"✅ <b>{ENTRY_TYPE_LABELS[entry.entry_type]}</b>: {sign}{money(entry.amount)}",
        f"{CATEGORY_LABELS[entry.category]} · {entry.entry_date.strftime('%d.%m.%Y')}",
    ]
    if entry.note:
        lines.append(f"<i>{html.escape(entry.note)}</i>")
    return "\n".join(lines)


# ---------------------------------------------------------------- reports


@dataclass
class PeriodSummary:
    income: int = 0
    expense: int = 0
    count: int = 0
    by_category: list[tuple[str, int]] = field(default_factory=list)  # expenses, largest first


async def summarize(session: AsyncSession, wallet_id: int, start: date, end: date) -> PeriodSummary:
    """Income/expense totals and expense split by category for start <= date < end."""
    res = await session.execute(
        select(FinanceEntry.entry_type, FinanceEntry.category, func.sum(FinanceEntry.amount), func.count())
        .where(
            FinanceEntry.wallet_id == wallet_id,
            FinanceEntry.entry_date >= start,
            FinanceEntry.entry_date < end,
            FinanceEntry.entry_type.in_((ENTRY_INCOME, ENTRY_EXPENSE)),
        )
        .group_by(FinanceEntry.entry_type, FinanceEntry.category)
    )
    summary = PeriodSummary()
    for entry_type, category, total, count in res.all():
        summary.count += int(count)
        if entry_type == ENTRY_INCOME:
            summary.income += int(total)
        else:
            summary.expense += int(total)
            summary.by_category.append((category, int(total)))
    summary.by_category.sort(key=lambda item: item[1], reverse=True)
    return summary


def month_bounds(day: date) -> tuple[date, date]:
    start = day.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1)
    return start, end


def _bar(value: int, top: int, width: int = 10) -> str:
    filled = max(1, round(width * value / top)) if top else 0
    return "█" * filled + "░" * (width - filled)


def format_summary(title: str, summary: PeriodSummary) -> str:
    lines = [f"📊 <b>{html.escape(title)}</b>", ""]
    if summary.count == 0:
        lines.append("Hali yozuv yo'q.")
        return "\n".join(lines)
    balance = summary.income - summary.expense
    lines += [
        f"Kirim: <b>{money(summary.income)}</b>",
        f"Chiqim: <b>{money(summary.expense)}</b>",
        f"Qoldiq: <b>{'+' if balance >= 0 else '−'}{money(abs(balance))}</b>",
    ]
    if summary.by_category:
        top = summary.by_category[0][1]
        lines += ["", "<b>Chiqimlar toifalar bo'yicha:</b>"]
        for category, total in summary.by_category:
            share = round(100 * total / summary.expense) if summary.expense else 0
            lines.append(f"{CATEGORY_LABELS[category]}\n<code>{_bar(total, top)}</code> {money(total)} ({share}%)")
    return "\n".join(lines)


@dataclass
class DebtSummary:
    owed_to_me: int  # lent minus returned
    i_owe: int  # borrowed minus repaid
    recent: Sequence[FinanceEntry]


async def debt_summary(session: AsyncSession, wallet_id: int) -> DebtSummary:
    res = await session.execute(
        select(FinanceEntry.entry_type, func.sum(FinanceEntry.amount))
        .where(FinanceEntry.wallet_id == wallet_id)
        .group_by(FinanceEntry.entry_type)
    )
    totals = {entry_type: int(total) for entry_type, total in res.all()}
    recent = (
        await session.execute(
            select(FinanceEntry)
            .where(
                FinanceEntry.wallet_id == wallet_id,
                FinanceEntry.entry_type.in_((ENTRY_LENT, ENTRY_BORROWED, ENTRY_LENT_RETURNED, ENTRY_BORROWED_REPAID)),
            )
            .order_by(FinanceEntry.entry_date.desc(), FinanceEntry.id.desc())
            .limit(10)
        )
    ).scalars().all()
    return DebtSummary(
        owed_to_me=totals.get(ENTRY_LENT, 0) - totals.get(ENTRY_LENT_RETURNED, 0),
        i_owe=totals.get(ENTRY_BORROWED, 0) - totals.get(ENTRY_BORROWED_REPAID, 0),
        recent=recent,
    )


def format_debts(debts: DebtSummary) -> str:
    lines = [
        "🤝 <b>Qarzlar</b>",
        "",
        f"Menga qaytarilishi kerak: <b>{money(max(debts.owed_to_me, 0))}</b>",
        f"Men qaytarishim kerak: <b>{money(max(debts.i_owe, 0))}</b>",
    ]
    if debts.recent:
        lines += ["", "<b>So'nggi yozuvlar:</b>"]
        for entry in debts.recent:
            note = f" — {html.escape(entry.note)}" if entry.note else ""
            lines.append(
                f"{entry.entry_date.strftime('%d.%m')} · {ENTRY_TYPE_LABELS[entry.entry_type]}: "
                f"{money(entry.amount)}{note}"
            )
    return "\n".join(lines)


# ---------------------------------------------------------------- 21:00 report

SendText = Callable[[int, str], Awaitable[object]]


async def send_evening_reports(session: AsyncSession, send: SendText, now: datetime | None = None) -> int:
    """Send today's summary to every member of wallets with the evening report on (skips empty days)."""
    day = today_tashkent(now)
    wallets = (await session.execute(select(FinanceWallet).where(FinanceWallet.daily_report.is_(True)))).scalars().all()
    sent = 0
    for wallet in wallets:
        summary = await summarize(session, wallet.id, day, day + timedelta(days=1))
        if summary.count == 0:
            continue
        text = format_summary(f"{wallet.name}: {day.strftime('%d.%m.%Y')} yakuni", summary)
        members = (
            await session.execute(
                select(User.telegram_id)
                .join(FinanceWalletMember, FinanceWalletMember.user_id == User.id)
                .where(FinanceWalletMember.wallet_id == wallet.id, User.telegram_id > 0)
            )
        ).scalars().all()
        for telegram_id in members:
            try:
                await send(telegram_id, text)
                sent += 1
            except Exception as exc:  # noqa: BLE001 - one member's failure must not stop the others
                logger.warning("Evening report for wallet %d to %d failed: %s", wallet.id, telegram_id, exc)
    return sent
