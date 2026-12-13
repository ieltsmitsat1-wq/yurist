"""Paying for a lawyer request inside the Mini App, confirmed automatically by TolovAPI.

One pending ``Transaction`` (method ``tolovapi``) is kept per request. Its ``transaction_ref`` is
``lreq-<request id>`` until a payment is opened, then ``lreq-<request id>:<payment id>``. A small
background watcher asks TolovAPI about the open payment every few seconds, so the payment is
recorded even when the client closes the Mini App right after transferring the money.
"""

import asyncio
import html
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from aiogram import Bot
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.bot_instance import bot
from app.db.models.lawyer_request import LawyerRequest
from app.db.models.transaction import Transaction
from app.db.models.user import User
from app.db.session import AsyncSessionLocal
from app.services import tolovapi
from app.services.payment_service import PaymentService

logger = logging.getLogger(__name__)

PAYMENT_METHOD = "tolovapi"
POLL_SECONDS = 3.0
# Keep watching a little past the expiry, in case money arrived in the last seconds
WATCH_GRACE_SECONDS = 90.0
# A payment this close to expiry is replaced rather than shown again
MIN_REMAINING_SECONDS = 20.0

# Tests swap these for an in-memory database and a mock bot
session_factory: Callable[[], Any] = AsyncSessionLocal
notify_bot: Bot = bot


@dataclass
class ActivePayment:
    transaction_id: int
    request_id: int
    payment_id: str
    order_id: str
    amount: int
    card_number: str
    expires_at: float
    status: str = tolovapi.STATUS_PENDING
    test: bool = False
    task: asyncio.Task[None] | None = field(default=None, repr=False)

    def view(self, now: float | None = None) -> dict[str, Any]:
        now = time.time() if now is None else now
        status = self.status
        if status == tolovapi.STATUS_PENDING and now > self.expires_at + WATCH_GRACE_SECONDS:
            status = tolovapi.STATUS_CANCEL
        return {
            "status": status,
            "amount": self.amount,
            "card_number": self.card_number,
            "expires_in": max(0, int(self.expires_at - now)),
        }


_active: dict[int, ActivePayment] = {}  # by transaction id
_locks: dict[int, asyncio.Lock] = {}


def reset_payments() -> None:
    """Forget open payments and stop their watchers (used by tests)."""
    for payment in _active.values():
        if payment.task and not payment.task.done():
            payment.task.cancel()
    _active.clear()
    _locks.clear()


def _base_ref(request_id: int) -> str:
    return f"lreq-{request_id}"


def payable_amount(price: Any) -> int:
    """Whole so'm of a service price, 0 when it has no number in it."""
    amount = PaymentService.extract_numeric_amount(price)
    return int(amount) if amount > 0 else 0


async def open_for_request(
    session: AsyncSession, user: User, request: LawyerRequest, price: Any
) -> bool:
    """Record what the request costs, ready for payment in the Mini App. False if nothing to pay."""
    amount = payable_amount(price)
    if amount <= 0 or not tolovapi.is_configured():
        return False
    await PaymentService.create_transaction(
        session,
        user,
        Decimal(amount),
        PAYMENT_METHOD,
        transaction_ref=_base_ref(request.id),
    )
    return True


async def find_transaction(session: AsyncSession, user: User, request_id: int) -> Transaction | None:
    """The client's TolovAPI transaction for this request; None for anyone else's request."""
    ref = _base_ref(request_id)
    stmt = (
        select(Transaction)
        .where(
            Transaction.user_id == user.id,
            Transaction.payment_method == PAYMENT_METHOD,
            or_(Transaction.transaction_ref == ref, Transaction.transaction_ref.like(f"{ref}:%")),
        )
        .order_by(Transaction.id.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def start_payment(session: AsyncSession, tx: Transaction, request_id: int) -> dict[str, Any]:
    """Open a TolovAPI payment for the transaction, or show the one still open."""
    if tx.payment_status == "completed":
        return {"status": tolovapi.STATUS_PAID}
    now = time.time()
    current = _active.get(tx.id)
    if (
        current
        and current.status == tolovapi.STATUS_PENDING
        and current.expires_at - now > MIN_REMAINING_SECONDS
    ):
        _ensure_watcher(current)
        return current.view(now)
    if current and current.status == tolovapi.STATUS_PENDING:
        try:
            await tolovapi.cancel_payment(current.payment_id)
        except tolovapi.TolovApiError as e:
            logger.info("Could not cancel TolovAPI payment for request #%d: %s", request_id, e)
        current.status = tolovapi.STATUS_CANCEL

    order_id = f"{_base_ref(request_id)}-{int(now)}"
    payment = await tolovapi.create_payment(int(tx.amount), order_id)
    tx.transaction_ref = f"{_base_ref(request_id)}:{payment.payment_id}"
    tx.payment_status = "pending"
    await session.commit()
    active = ActivePayment(
        transaction_id=tx.id,
        request_id=request_id,
        payment_id=payment.payment_id,
        order_id=order_id,
        amount=payment.amount,
        card_number=payment.card_number,
        expires_at=payment.expires_at,
    )
    if current and current.task and not current.task.done():
        current.task.cancel()
    _active[tx.id] = active
    _ensure_watcher(active)
    logger.info("Opened TolovAPI payment for lawyer request #%d", request_id)
    return active.view(now)


def payment_view(tx: Transaction) -> dict[str, Any]:
    """Where the request's payment stands, for the Mini App's polling."""
    if tx.payment_status == "completed":
        return {"status": tolovapi.STATUS_PAID}
    active = _active.get(tx.id)
    if active is None:
        return {"status": "none"}
    if active.status == tolovapi.STATUS_PENDING:
        _ensure_watcher(active)
    return active.view()


def _ensure_watcher(payment: ActivePayment) -> None:
    if payment.task is None or payment.task.done():
        payment.task = asyncio.create_task(_watch(payment))


async def _watch(payment: ActivePayment) -> None:
    """Ask TolovAPI about the payment until it is paid, cancelled or long expired."""
    while payment.status == tolovapi.STATUS_PENDING:
        if time.time() > payment.expires_at + WATCH_GRACE_SECONDS:
            payment.status = tolovapi.STATUS_CANCEL
            return
        await asyncio.sleep(POLL_SECONDS)
        try:
            await check_once(payment)
        except tolovapi.TolovApiError as e:
            logger.info("TolovAPI status check failed for request #%d: %s", payment.request_id, e)
        except Exception:
            logger.exception("Payment watcher for request #%d failed", payment.request_id)


async def check_once(payment: ActivePayment) -> str:
    """One status check; records the payment when TolovAPI says it is paid."""
    result = await tolovapi.payment_status(payment.payment_id)
    if result.status == tolovapi.STATUS_PAID:
        if result.order_id and result.order_id != payment.order_id:
            logger.warning(
                "TolovAPI payment for request #%d reports another order; ignored", payment.request_id
            )
            return payment.status
        payment.test = result.test
        await _mark_paid(payment)
        payment.status = tolovapi.STATUS_PAID
    elif result.status == tolovapi.STATUS_CANCEL:
        payment.status = tolovapi.STATUS_CANCEL
    return payment.status


async def _mark_paid(payment: ActivePayment) -> None:
    lock = _locks.setdefault(payment.transaction_id, asyncio.Lock())
    async with lock, session_factory() as session:
        tx = await session.get(Transaction, payment.transaction_id)
        if tx is None or tx.payment_status == "completed":
            return
        if payment.test and tx.transaction_ref and not tx.transaction_ref.endswith(":test"):
            tx.transaction_ref = f"{tx.transaction_ref}:test"
        await PaymentService.confirm_payment(session, tx.id)
        user = await session.get(User, tx.user_id)
        await _notify_staff(session, payment, user)


async def _notify_staff(session: AsyncSession, payment: ActivePayment, user: User | None) -> None:
    from app.bot.handlers.public import lawyer_request as lr

    name = html.escape((user.full_name if user else None) or "Noma'lum", quote=False)
    phone = html.escape((user.phone_number if user else None) or "—", quote=False)
    amount = f"{payment.amount:,}".replace(",", " ")
    text = (
        f"✅ <b>To'lov qabul qilindi</b> — murojaat №{payment.request_id}\n\n"
        f"💵 <b>Summa:</b> {amount} so'm\n"
        f"👤 <b>Mijoz:</b> {name}\n"
        f"📱 <b>Telefon:</b> {phone}\n"
        "🤖 AvtoTolovApp orqali avtomatik tasdiqlandi."
    )
    if payment.test:
        text += "\n🧪 Bu sinov to'lovi (haqiqiy pul tushmagan)."
    for chat_id in await lr.staff_chat_ids(session):
        try:
            await notify_bot.send_message(chat_id, text)
        except Exception as e:  # noqa: BLE001
            logger.warning("Could not tell chat %s about paid request #%d: %s", chat_id, payment.request_id, e)
