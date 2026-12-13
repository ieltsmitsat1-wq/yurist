"""Legal CRM endpoints for web dashboard and lawyer intake pipeline."""

import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import get_redis_client
from app.db.models.appointment import Appointment
from app.db.models.inquiry import Inquiry
from app.db.models.service import Service
from app.db.models.user import User
from app.db.session import get_db_session

router = APIRouter(prefix="/crm", tags=["crm"])
logger = logging.getLogger(__name__)


class InquiryApprovalRequest(BaseModel):
    final_response: str
    lawyer_id: int | None = None
    send_to_client: bool = False


APPOINTMENT_STATUSES = ("pending_payment", "confirmed", "completed", "cancelled")


class AppointmentStatusUpdate(BaseModel):
    status: str


@router.get("/leads")
async def list_leads(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    lead_status: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List captured leads and client profiles."""
    stmt = select(User).order_by(User.created_at.desc()).limit(limit)
    if lead_status:
        stmt = stmt.where(User.lead_status == lead_status)
    res = await session.execute(stmt)
    users = res.scalars().all()

    return [
        {
            "id": u.id,
            "telegram_id": u.telegram_id,
            "full_name": u.full_name,
            "phone_number": u.phone_number,
            "language": u.language,
            "lead_status": u.lead_status,
            "free_questions_left": u.free_questions_left,
            "is_subscribed": u.is_subscribed,
            "created_at": u.created_at.isoformat() if u.created_at else None,
        }
        for u in users
    ]


@router.get("/inquiries")
async def list_inquiries(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    risk_level: str | None = None,
    inquiry_status: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List legal inquiries, risk evaluations, and express audits."""
    stmt = select(Inquiry).order_by(Inquiry.created_at.desc()).limit(limit)
    if risk_level:
        stmt = stmt.where(Inquiry.risk_level == risk_level)
    if inquiry_status:
        stmt = stmt.where(Inquiry.status == inquiry_status)
    res = await session.execute(stmt)
    inquiries = res.scalars().all()

    return [
        {
            "id": inq.id,
            "user_id": inq.user_id,
            "channel": inq.channel,
            "detected_category": inq.detected_category,
            "question_text": inq.question_text,
            "stt_transcript": inq.stt_transcript,
            "risk_level": inq.risk_level,
            "risk_score": inq.risk_score,
            "ai_draft_response": inq.ai_draft_response,
            "ai_upsell_offer": inq.ai_upsell_offer,
            "final_response": inq.final_response,
            "status": inq.status,
            "created_at": inq.created_at.isoformat() if inq.created_at else None,
        }
        for inq in inquiries
    ]


@router.get("/appointments")
async def list_appointments(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status_filter: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """List scheduled consultation appointments with client and service details."""
    stmt = (
        select(Appointment, User, Service)
        .join(User, Appointment.user_id == User.id)
        .outerjoin(Service, Appointment.service_id == Service.id)
        .order_by(Appointment.scheduled_at.desc())
        .limit(limit)
    )
    if status_filter:
        stmt = stmt.where(Appointment.status == status_filter)
    res = await session.execute(stmt)

    return [
        {
            "id": appt.id,
            "user_id": appt.user_id,
            "service_id": appt.service_id,
            "service_title": service.title_uz if service else None,
            "client_name": user.full_name,
            "phone_number": user.phone_number,
            "platform": user.platform,
            "appointment_type": appt.appointment_type,
            "scheduled_at": appt.scheduled_at.isoformat() if appt.scheduled_at else None,
            "status": appt.status,
            "created_at": appt.created_at.isoformat() if appt.created_at else None,
        }
        for appt, user, service in res.all()
    ]


@router.put("/appointments/{appointment_id}/status")
async def update_appointment_status(
    appointment_id: int,
    payload: AppointmentStatusUpdate,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    """Move an appointment through its lifecycle (confirmed, completed, cancelled)."""
    if payload.status not in APPOINTMENT_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Noto'g'ri holat. Ruxsat etilgan: {', '.join(APPOINTMENT_STATUSES)}",
        )
    appt = await session.get(Appointment, appointment_id)
    if not appt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")
    appt.status = payload.status
    await session.commit()
    return {"ok": True, "id": appt.id, "status": appt.status}


@router.post("/inquiries/{inquiry_id}/approve")
async def approve_inquiry(
    inquiry_id: int,
    payload: InquiryApprovalRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[Any, Depends(get_redis_client)],
) -> dict[str, Any]:
    """Lawyer approves or edits an AI draft legal response."""
    final_response = payload.final_response.strip()
    if not final_response:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tasdiqlash uchun javob bo'sh bo'lmasligi kerak",
        )

    stmt = select(Inquiry).where(Inquiry.id == inquiry_id)
    res = await session.execute(stmt)
    inquiry = res.scalar_one_or_none()
    if not inquiry:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inquiry not found")

    inquiry.final_response = final_response
    inquiry.status = "approved"
    inquiry.lawyer_id = payload.lawyer_id
    inquiry.answered_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(inquiry)

    delivered = False
    delivery_error: str | None = None
    if payload.send_to_client:
        delivered, delivery_error = await _deliver_to_client(
            session, inquiry.user_id, final_response, redis_client
        )

    return {
        "ok": True,
        "inquiry_id": inquiry.id,
        "status": inquiry.status,
        "delivered": delivered,
        "delivery_error": delivery_error,
    }


async def _deliver_to_client(
    session: AsyncSession, user_id: int, text: str, redis_client: Any
) -> tuple[bool, str | None]:
    """Send a lawyer-approved answer to the client's Telegram or Instagram chat."""
    from app.bot.bot_instance import bot
    from app.services.chat_service import ChatService

    try:
        await ChatService.send_lawyer_reply(
            session=session, bot=bot, user_id=user_id, text=text, redis_client=redis_client
        )
        return True, None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Approved answer delivery failed for user %d: %s", user_id, exc)
        return False, str(exc)


class LeadStatusUpdate(BaseModel):
    lead_status: str  # new, express_audit, proposal_sent, appointment_booked, closed_won
    full_name: str | None = None
    phone_number: str | None = None


class LeadProfileUpdate(BaseModel):
    full_name: str | None = None
    phone_number: str | None = None
    lead_status: str | None = None
    free_questions_left: int | None = Field(default=None, ge=0, le=1000)


@router.get("/leads/{user_id}")
async def get_lead_detail(
    user_id: int,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    """Get detailed lead/user info with inquiry and referral stats."""
    stmt = select(User).where(User.id == user_id)
    res = await session.execute(stmt)
    user = res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    # Count inquiries
    inq_stmt = select(func.count(Inquiry.id)).where(Inquiry.user_id == user_id)
    inq_res = await session.execute(inq_stmt)
    inquiry_count = inq_res.scalar() or 0

    # Count referrals
    ref_stmt = select(func.count(User.id)).where(User.referred_by_id == user_id)
    ref_res = await session.execute(ref_stmt)
    referral_count = ref_res.scalar() or 0

    return {
        "id": user.id,
        "telegram_id": user.telegram_id,
        "full_name": user.full_name,
        "phone_number": user.phone_number,
        "language": user.language,
        "lead_status": user.lead_status,
        "free_questions_left": user.free_questions_left,
        "is_subscribed": user.is_subscribed,
        "referral_code": user.referral_code,
        "referred_by_id": user.referred_by_id,
        "inquiry_count": inquiry_count,
        "referral_count": referral_count,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.put("/leads/{user_id}/status")
async def update_lead_status(
    user_id: int,
    payload: LeadStatusUpdate,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    """Update a lead's pipeline stage."""
    stmt = select(User).where(User.id == user_id)
    res = await session.execute(stmt)
    user = res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.lead_status = payload.lead_status
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip() or None
    if payload.phone_number is not None:
        user.phone_number = payload.phone_number.strip() or None
    await session.commit()
    await session.refresh(user)
    return {
        "ok": True,
        "id": user.id,
        "full_name": user.full_name,
        "phone_number": user.phone_number,
        "lead_status": user.lead_status,
    }


@router.put("/leads/{user_id}/profile")
async def update_lead_profile(
    user_id: int,
    payload: LeadProfileUpdate,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    """Update editable customer profile fields from CRM inbox."""
    stmt = select(User).where(User.id == user_id)
    res = await session.execute(stmt)
    user = res.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip() or None
    if payload.phone_number is not None:
        user.phone_number = payload.phone_number.strip() or None
    if payload.lead_status is not None:
        user.lead_status = payload.lead_status
    if payload.free_questions_left is not None:
        user.free_questions_left = payload.free_questions_left

    await session.commit()
    await session.refresh(user)
    return {
        "ok": True,
        "id": user.id,
        "full_name": user.full_name,
        "phone_number": user.phone_number,
        "lead_status": user.lead_status,
        "free_questions_left": user.free_questions_left,
    }
