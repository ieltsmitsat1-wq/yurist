"""Payment buttons (pay_ok / pay_done / pay_cancel) only work for staff.

Any Telegram client can send arbitrary callback data for a message it can see, so a client
must not be able to confirm its own payment or cancel someone else's from its private chat.
"""

from collections.abc import AsyncGenerator
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.bot.handlers.public.services import (
    handle_payment_approval,
    handle_payment_rejection,
    handle_service_completed,
)
from app.core.config import settings
from app.db.base import Base
from app.db.models.org_settings import OrgSettings
from app.db.models.transaction import Transaction
from app.db.models.user import User

LAWYER_ID = 5550001
CLIENT_ID = 7770001
OTHER_CLIENT_ID = 7770002
STAFF_GROUP_ID = -1009990001


@pytest.fixture
async def db() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


@pytest.fixture(autouse=True)
def staff_config() -> AsyncGenerator[None, None]:
    org = OrgSettings(office_address="Toshkent", contact_phone="+998901234567", working_hours="09:00 - 18:00")
    with (
        patch.object(settings, "LAWYER_TELEGRAM_ID", LAWYER_ID),
        patch.object(settings, "ADMIN_TELEGRAM_IDS", ""),
        patch.object(settings, "ADMIN_GROUP_ID", STAFF_GROUP_ID),
        patch(
            "app.services.org_settings_service.OrgSettingsService.get_settings",
            new_callable=AsyncMock,
            return_value=org,
        ),
    ):
        yield


async def _pending_tx(db: AsyncSession, status: str = "pending") -> Transaction:
    client = User(telegram_id=OTHER_CLIENT_ID, full_name="Mijoz", language="uz")
    db.add(client)
    await db.flush()
    tx = Transaction(user_id=client.id, amount=150000, payment_method="p2p_card", payment_status=status)
    db.add(tx)
    await db.commit()
    return tx


def _callback(data: str, presser_id: int, chat_id: int, chat_type: str) -> MagicMock:
    cb = MagicMock()
    cb.data = data
    cb.from_user = SimpleNamespace(id=presser_id, full_name="Bosgan odam")
    cb.answer = AsyncMock()
    cb.message = MagicMock(spec=Message)
    cb.message.chat = SimpleNamespace(id=chat_id, type=chat_type)
    cb.message.caption = None
    cb.message.text = "To'lov cheki"
    cb.message.edit_text = AsyncMock()
    cb.message.edit_caption = AsyncMock()
    return cb


def _bot() -> MagicMock:
    bot = MagicMock()
    bot.send_message = AsyncMock()
    bot.send_location = AsyncMock()
    bot.get_me = AsyncMock(return_value=SimpleNamespace(username="test_bot"))
    return bot


def _was_denied(cb: MagicMock) -> bool:
    args, kwargs = cb.answer.call_args
    return "Ruxsat yo'q" in args[0] and kwargs.get("show_alert") is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "handler, action",
    [
        (handle_payment_approval, "pay_ok"),
        (handle_payment_rejection, "pay_cancel"),
        (handle_service_completed, "pay_done"),
    ],
)
async def test_client_cannot_press_payment_buttons_from_private_chat(
    db: AsyncSession, handler: object, action: str
) -> None:
    tx = await _pending_tx(db, status="pending" if action != "pay_done" else "completed")
    before = tx.payment_status
    bot = _bot()
    cb = _callback(f"{action}:tx_{tx.id}", CLIENT_ID, CLIENT_ID, "private")

    await handler(cb, db, bot)  # type: ignore[operator]

    await db.refresh(tx)
    assert tx.payment_status == before
    assert _was_denied(cb)
    bot.send_message.assert_not_called()
    cb.message.edit_text.assert_not_called()


@pytest.mark.asyncio
async def test_client_cannot_target_another_user_by_id(db: AsyncSession) -> None:
    tx = await _pending_tx(db)
    bot = _bot()
    cb = _callback(f"pay_done:u_{tx.user_id}", CLIENT_ID, CLIENT_ID, "private")

    await handle_service_completed(cb, db, bot)

    assert _was_denied(cb)
    bot.send_message.assert_not_called()


@pytest.mark.asyncio
async def test_unknown_group_is_not_trusted(db: AsyncSession) -> None:
    tx = await _pending_tx(db)
    cb = _callback(f"pay_ok:tx_{tx.id}", CLIENT_ID, -1001112223334, "supergroup")

    await handle_payment_approval(cb, db, _bot())

    await db.refresh(tx)
    assert tx.payment_status == "pending"
    assert _was_denied(cb)


@pytest.mark.asyncio
async def test_lawyer_can_confirm_payment(db: AsyncSession) -> None:
    tx = await _pending_tx(db)
    bot = _bot()
    cb = _callback(f"pay_ok:tx_{tx.id}", LAWYER_ID, LAWYER_ID, "private")

    await handle_payment_approval(cb, db, bot)

    await db.refresh(tx)
    assert tx.payment_status == "completed"
    assert bot.send_message.await_args.kwargs["chat_id"] == OTHER_CLIENT_ID
    assert not _was_denied(cb)


@pytest.mark.asyncio
async def test_press_inside_staff_group_is_allowed(db: AsyncSession) -> None:
    tx = await _pending_tx(db)
    # A group member who has no role of their own still works inside the staff group
    cb = _callback(f"pay_cancel:tx_{tx.id}", 4440001, STAFF_GROUP_ID, "supergroup")

    await handle_payment_rejection(cb, db, _bot())

    await db.refresh(tx)
    assert tx.payment_status == "failed"


@pytest.mark.asyncio
async def test_confirmed_payment_cannot_be_cancelled(db: AsyncSession) -> None:
    tx = await _pending_tx(db, status="completed")
    cb = _callback(f"pay_cancel:tx_{tx.id}", LAWYER_ID, LAWYER_ID, "private")

    await handle_payment_rejection(cb, db, _bot())

    await db.refresh(tx)
    assert tx.payment_status == "completed"


@pytest.mark.asyncio
async def test_unpaid_service_cannot_be_marked_done(db: AsyncSession) -> None:
    tx = await _pending_tx(db)
    bot = _bot()
    cb = _callback(f"pay_done:tx_{tx.id}", LAWYER_ID, LAWYER_ID, "private")

    await handle_service_completed(cb, db, bot)

    await db.refresh(tx)
    assert tx.payment_status == "pending"
    bot.send_message.assert_not_called()
