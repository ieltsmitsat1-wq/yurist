"""Tests for admin features that previously had only half an implementation."""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1 import crm
from app.api.v1.instagram import get_instagram_ai_pause
from app.api.v1.instagram import router as instagram_router
from app.core.security import verify_admin_access
from app.db.base import Base
from app.db.models.appointment import Appointment
from app.db.models.inquiry import Inquiry
from app.db.models.user import User


@pytest.fixture
async def async_session() -> AsyncGenerator[AsyncSession, None]:
    """Provide an isolated in-memory SQLite session."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


class _Redis:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def exists(self, key: str) -> int:
        return int(key in self.store)


async def _make_user(session: AsyncSession) -> User:
    user = User(telegram_id=777001, full_name="Ali Valiyev", phone_number="+998901112233")
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


def test_instagram_admin_routes_require_auth_but_webhook_stays_public() -> None:
    """Admin-facing Instagram routes must carry the admin dependency; Meta webhooks must not."""
    for route in instagram_router.routes:
        assert isinstance(route, APIRoute)
        guarded = any(dep.call is verify_admin_access for dep in route.dependant.dependencies)
        if route.path.endswith("/webhook"):
            assert not guarded, route.path
        else:
            assert guarded, route.path


@pytest.mark.asyncio
async def test_instagram_pause_status_endpoint() -> None:
    redis = _Redis()
    redis.store["ig_ai_pause:ig_42"] = "1"
    res = await get_instagram_ai_pause(instagram_id="ig_42", redis_client=redis)
    assert res == {"instagram_id": "ig_42", "paused": True}
    res = await get_instagram_ai_pause(instagram_id="ig_other", redis_client=redis)
    assert res["paused"] is False


@pytest.mark.asyncio
async def test_list_appointments_includes_client_details(async_session: AsyncSession) -> None:
    user = await _make_user(async_session)
    async_session.add(
        Appointment(user_id=user.id, appointment_type="offline", status="confirmed", scheduled_at=datetime.now(UTC))
    )
    await async_session.commit()

    rows = await crm.list_appointments(session=async_session)
    assert len(rows) == 1
    assert rows[0]["client_name"] == "Ali Valiyev"
    assert rows[0]["phone_number"] == "+998901112233"
    assert rows[0]["status"] == "confirmed"


@pytest.mark.asyncio
async def test_update_appointment_status(async_session: AsyncSession) -> None:
    user = await _make_user(async_session)
    appt = Appointment(user_id=user.id, status="confirmed", scheduled_at=datetime.now(UTC))
    async_session.add(appt)
    await async_session.commit()

    res = await crm.update_appointment_status(
        appointment_id=appt.id, payload=crm.AppointmentStatusUpdate(status="completed"), session=async_session
    )
    assert res["status"] == "completed"

    with pytest.raises(HTTPException) as bad:
        await crm.update_appointment_status(
            appointment_id=appt.id, payload=crm.AppointmentStatusUpdate(status="bogus"), session=async_session
        )
    assert bad.value.status_code == 400

    with pytest.raises(HTTPException) as missing:
        await crm.update_appointment_status(
            appointment_id=99999, payload=crm.AppointmentStatusUpdate(status="completed"), session=async_session
        )
    assert missing.value.status_code == 404


@pytest.mark.asyncio
async def test_approve_inquiry_optionally_delivers_to_client(async_session: AsyncSession) -> None:
    user = await _make_user(async_session)
    inquiry = Inquiry(user_id=user.id, question_text="Ijara shartnomasi", ai_draft_response="Draft")
    async_session.add(inquiry)
    await async_session.commit()

    with patch("app.services.chat_service.ChatService.send_lawyer_reply", new_callable=AsyncMock) as send:
        res = await crm.approve_inquiry(
            inquiry_id=inquiry.id,
            payload=crm.InquiryApprovalRequest(final_response="Yakuniy javob"),
            session=async_session,
            redis_client=_Redis(),
        )
        assert res["status"] == "approved"
        assert res["delivered"] is False
        send.assert_not_called()

        res = await crm.approve_inquiry(
            inquiry_id=inquiry.id,
            payload=crm.InquiryApprovalRequest(final_response="Yakuniy javob", send_to_client=True),
            session=async_session,
            redis_client=_Redis(),
        )
        assert res["delivered"] is True
        assert send.await_args is not None
        assert send.await_args.kwargs["text"] == "Yakuniy javob"
        assert send.await_args.kwargs["user_id"] == user.id


@pytest.mark.asyncio
async def test_approve_inquiry_reports_delivery_failure(async_session: AsyncSession) -> None:
    user = await _make_user(async_session)
    inquiry = Inquiry(user_id=user.id, question_text="Savol")
    async_session.add(inquiry)
    await async_session.commit()

    with patch(
        "app.services.chat_service.ChatService.send_lawyer_reply",
        new_callable=AsyncMock,
        side_effect=RuntimeError("bot blocked"),
    ):
        res = await crm.approve_inquiry(
            inquiry_id=inquiry.id,
            payload=crm.InquiryApprovalRequest(final_response="Javob", send_to_client=True),
            session=async_session,
            redis_client=_Redis(),
        )
    assert res["status"] == "approved"
    assert res["delivered"] is False
    assert res["delivery_error"] == "bot blocked"
