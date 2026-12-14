"""System Settings, Access Control, and Bot Configuration endpoints."""

import logging
from typing import Any

from dotenv import set_key
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import menu_sections
from app.core.config import settings
from app.db.session import get_db_session
from app.services.access_service import AccessService
from app.services.bot_menu_service import BotMenuService
from app.services.inquiry_debouncer import inquiry_debouncer

router = APIRouter(prefix="/settings", tags=["settings"])
logger = logging.getLogger(__name__)

ENV_FILE = ".env"


# --- Legacy / Global Bot Settings ---

class BotSettingsResponse(BaseModel):
    lawyer_telegram_id: int | None
    admin_group_id: int | None
    admin_telegram_ids: str
    inquiry_debounce_seconds: float = 3.0


class BotSettingsUpdate(BaseModel):
    lawyer_telegram_id: int | None = None
    admin_group_id: int | None = None
    admin_telegram_ids: str | None = None
    inquiry_debounce_seconds: float | None = None


@router.get("/bot", response_model=BotSettingsResponse)
async def get_bot_settings() -> dict[str, Any]:
    """Get current bot dynamic settings."""
    return {
        "lawyer_telegram_id": settings.LAWYER_TELEGRAM_ID,
        "admin_group_id": settings.ADMIN_GROUP_ID,
        "admin_telegram_ids": settings.ADMIN_TELEGRAM_IDS,
        "inquiry_debounce_seconds": inquiry_debouncer.debounce_seconds,
    }


@router.put("/bot", response_model=BotSettingsResponse)
async def update_bot_settings(payload: BotSettingsUpdate) -> dict[str, Any]:
    """Update bot dynamic settings in memory and .env file."""
    try:
        if payload.lawyer_telegram_id is not None:
            settings.LAWYER_TELEGRAM_ID = payload.lawyer_telegram_id
            set_key(ENV_FILE, "LAWYER_TELEGRAM_ID", str(payload.lawyer_telegram_id))

        if payload.admin_group_id is not None:
            settings.ADMIN_GROUP_ID = payload.admin_group_id
            set_key(ENV_FILE, "ADMIN_GROUP_ID", str(payload.admin_group_id))

        if payload.admin_telegram_ids is not None:
            settings.ADMIN_TELEGRAM_IDS = payload.admin_telegram_ids
            set_key(ENV_FILE, "ADMIN_TELEGRAM_IDS", payload.admin_telegram_ids)

        if payload.inquiry_debounce_seconds is not None:
            settings.INQUIRY_DEBOUNCE_SECONDS = payload.inquiry_debounce_seconds
            inquiry_debouncer.debounce_seconds = payload.inquiry_debounce_seconds
            set_key(ENV_FILE, "INQUIRY_DEBOUNCE_SECONDS", str(payload.inquiry_debounce_seconds))

        return {
            "lawyer_telegram_id": settings.LAWYER_TELEGRAM_ID,
            "admin_group_id": settings.ADMIN_GROUP_ID,
            "admin_telegram_ids": settings.ADMIN_TELEGRAM_IDS,
            "inquiry_debounce_seconds": inquiry_debouncer.debounce_seconds,
        }
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to update settings: {e}",
        )


# --- Access Management: Lawyers, Groups, Admins ---

class SystemAccessResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    telegram_id: int | None = None
    instagram_id: str | None = None
    role: str
    name: str
    description: str | None = None
    is_active: bool
    created_at: Any = None
    lead_topic_id: int | None = None
    contact_topic_id: int | None = None
    payment_topic_id: int | None = None


class SystemAccessCreate(BaseModel):
    telegram_id: int | None = None
    instagram_id: str | None = None
    role: str = "lawyer"  # lawyer, group, admin
    name: str
    description: str | None = None
    is_active: bool = True
    lead_topic_id: int | None = None
    contact_topic_id: int | None = None
    payment_topic_id: int | None = None


class SystemAccessUpdate(BaseModel):
    telegram_id: int | None = None
    instagram_id: str | None = None
    role: str | None = None
    name: str | None = None
    description: str | None = None
    is_active: bool | None = None
    lead_topic_id: int | None = None
    contact_topic_id: int | None = None
    payment_topic_id: int | None = None


async def _apply_role_change(telegram_id: int) -> None:
    from app.bot.bot_instance import bot
    from app.bot.role_sync import apply_role_change

    try:
        await apply_role_change(bot, telegram_id)
    except Exception:
        logger.exception("Could not apply role change in bot for %s", telegram_id)


def _schedule_role_sync(background_tasks: BackgroundTasks, *telegram_ids: int | None) -> None:
    """After the response, make role changes of these Telegram users take effect in the bot."""
    for telegram_id in {t for t in telegram_ids if t is not None and t > 0}:
        background_tasks.add_task(_apply_role_change, telegram_id)


@router.get("/access", response_model=list[SystemAccessResponse])
async def get_system_access_list(
    role: str | None = Query(default=None, description="Filter by role: lawyer, group, admin"),
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Any:
    """List all authorized system access entries (lawyers, groups, admins)."""
    return await AccessService.get_all(session, role=role)


@router.post("/access", response_model=SystemAccessResponse, status_code=status.HTTP_201_CREATED)
async def create_system_access(
    payload: SystemAccessCreate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Any:
    """Create a new authorized lawyer, group, or admin."""
    _schedule_role_sync(background_tasks, payload.telegram_id)
    try:
        return await AccessService.create(
            session=session,
            telegram_id=payload.telegram_id,
            instagram_id=payload.instagram_id,
            role=payload.role,
            name=payload.name,
            description=payload.description,
            is_active=payload.is_active,
            lead_topic_id=payload.lead_topic_id,
            contact_topic_id=payload.contact_topic_id,
            payment_topic_id=payload.payment_topic_id,
        )
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(val_err),
        )
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create access entry: {e}",
        )


@router.put("/access/{access_id}", response_model=SystemAccessResponse)
async def update_system_access(
    access_id: int,
    payload: SystemAccessUpdate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Any:
    """Update an existing system access entry."""
    existing = await AccessService.get_by_id(session, access_id)
    _schedule_role_sync(background_tasks, existing.telegram_id if existing else None, payload.telegram_id)
    try:
        updated = await AccessService.update(
            session=session,
            access_id=access_id,
            **payload.model_dump(exclude_unset=True),
        )
        if not updated:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Access entry not found",
            )
        return updated
    except ValueError as val_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(val_err),
        )
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to update access entry: {e}",
        )


class InstagramRoleUpdate(BaseModel):
    role: str | None = None  # "lawyer", "admin" or null to make the account a regular client
    name: str = ""


@router.put("/instagram-roles/{instagram_id}")
async def set_instagram_role(
    instagram_id: str,
    payload: InstagramRoleUpdate,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Assign or remove a team role for an Instagram account (used from the inbox)."""
    role = (payload.role or "").strip() or None
    try:
        access = await AccessService.set_instagram_role(
            session, instagram_id.strip(), role, payload.name.strip()
        )
    except ValueError as val_err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(val_err))
    return {"instagram_id": instagram_id, "role": access.role if access else None}


class TelegramRoleUpdate(BaseModel):
    role: str | None = None  # "lawyer", "admin" or null to make the account a regular client
    name: str = ""


@router.put("/telegram-roles/{telegram_id}")
async def set_telegram_role(
    telegram_id: int,
    payload: TelegramRoleUpdate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """Assign or remove a team role for a Telegram user (used from the inbox)."""
    if telegram_id <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Noto'g'ri Telegram ID")
    role = (payload.role or "").strip() or None
    try:
        access = await AccessService.set_telegram_role(session, telegram_id, role, payload.name.strip())
    except ValueError as val_err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(val_err))
    _schedule_role_sync(background_tasks, telegram_id)
    return {"telegram_id": telegram_id, "role": access.role if access else None}


# --- Bot main-menu sections (switched off = hidden from clients, lawyers/admins still see them) ---

class BotMenuSectionResponse(BaseModel):
    key: str
    title_uz: str
    title_ru: str
    enabled: bool
    default_enabled: bool
    commands: list[str]


class BotMenuUpdate(BaseModel):
    sections: dict[str, bool]


def _menu_sections_response(states: dict[str, bool]) -> list[BotMenuSectionResponse]:
    return [
        BotMenuSectionResponse(
            key=s.key,
            title_uz=s.buttons["uz"],
            title_ru=s.buttons["ru"],
            enabled=states[s.key],
            default_enabled=s.default_enabled,
            commands=[f"/{c}" for c in s.commands],
        )
        for s in menu_sections.SECTIONS
    ]


async def _republish_bot_commands() -> None:
    """Refresh the clients' slash-command menu in Telegram after switches change."""
    from app.bot.bot_instance import bot
    from app.bot.handlers.public.commands import setup_bot_commands

    await setup_bot_commands(bot)


@router.get("/bot-menu", response_model=list[BotMenuSectionResponse])
async def get_bot_menu_sections(
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[BotMenuSectionResponse]:
    """List the bot's main-menu sections and whether each is open to clients."""
    return _menu_sections_response(await BotMenuService.get_states(session))


@router.put("/bot-menu", response_model=list[BotMenuSectionResponse])
async def update_bot_menu_sections(
    payload: BotMenuUpdate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> list[BotMenuSectionResponse]:
    """Open or close main-menu sections for clients; takes effect in the bot immediately."""
    try:
        states = await BotMenuService.set_states(session, payload.sections)
    except ValueError as val_err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(val_err))
    background_tasks.add_task(_republish_bot_commands)
    return _menu_sections_response(states)


@router.delete("/access/{access_id}")
async def delete_system_access(
    access_id: int,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, bool]:
    """Delete a system access entry."""
    existing = await AccessService.get_by_id(session, access_id)
    _schedule_role_sync(background_tasks, existing.telegram_id if existing else None)
    success = await AccessService.delete(session, access_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Access entry not found",
        )
    return {"ok": True}


# --- Prompts Management ---

class PromptsUpdate(BaseModel):
    prompts: dict[str, str]


@router.get("/prompts")
async def get_prompts() -> dict[str, Any]:
    """Get all AI prompts."""
    from app.services.ai.prompts import PromptManager

    return {"prompts": PromptManager.get_all()}


@router.put("/prompts")
async def update_prompts(payload: PromptsUpdate) -> dict[str, Any]:
    """Update AI prompts."""
    from app.services.ai.prompts import PromptManager

    try:
        PromptManager.save_all(payload.prompts)
        return {"prompts": PromptManager.get_all()}
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to update prompts: {e}",
        )


# --- Organization & Payment Profile Settings ---

class OrgSettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    card_number: str
    card_holder: str
    contact_phone: str
    office_address: str
    working_hours: str


class OrgSettingsUpdate(BaseModel):
    card_number: str | None = None
    card_holder: str | None = None
    contact_phone: str | None = None
    office_address: str | None = None
    working_hours: str | None = None
    # Required only when the payment card changes: clients pay to this card.
    current_password: str | None = None


def _card_tail(card_number: str | None) -> str:
    digits = "".join(ch for ch in card_number or "" if ch.isdigit())
    return f"**** {digits[-4:]}" if digits else "(bo'sh)"


async def _alert_card_change(recipients: set[int], text: str) -> None:
    """Tell the firm's admins and lawyers in Telegram that the payment card was changed."""
    from app.bot.bot_instance import bot

    for chat_id in recipients:
        try:
            await bot.send_message(chat_id, text)
        except Exception:
            logger.exception("Could not send the card change alert to %s", chat_id)


@router.get("/organization", response_model=OrgSettingsResponse)
async def get_org_settings(
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Any:
    """Get organization contact and payment card settings."""
    from app.services.org_settings_service import OrgSettingsService

    return await OrgSettingsService.get_settings(session)


@router.put("/organization", response_model=OrgSettingsResponse)
async def update_org_settings(
    payload: OrgSettingsUpdate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Any:
    """Update organization contact and payment card settings.

    Clients pay to the card shown here, so changing it needs the CRM password again and
    every admin and lawyer gets a Telegram alert.
    """
    from app.api.v1.auth import credentials_match, current_username
    from app.services.org_settings_service import OrgSettingsService

    update_dict = payload.model_dump(exclude_unset=True, exclude={"current_password"})
    current = await OrgSettingsService.get_settings(session)

    def changed(field: str) -> bool:
        new_value = update_dict.get(field)
        return new_value is not None and new_value.strip() != (getattr(current, field) or "").strip()

    card_changed = changed("card_number") or changed("card_holder")
    if card_changed:
        password = (payload.current_password or "").strip()
        username = await current_username(session)
        if not password or not await credentials_match(session, username, password):
            logger.warning("Payment card change refused: the CRM password was missing or wrong.")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Karta ma'lumotini o'zgartirish uchun joriy CRM parolini to'g'ri kiriting",
            )
        old_tail = _card_tail(current.card_number)
        old_holder = current.card_holder

    result = await OrgSettingsService.update_settings(session, **update_dict)

    if card_changed:
        new_tail = _card_tail(result.card_number)
        logger.warning(
            "Payment card changed in CRM: %s (%s) -> %s (%s)",
            old_tail, old_holder, new_tail, result.card_holder,
        )
        recipients = await AccessService.get_active_admin_ids(session)
        recipients |= await AccessService.get_active_lawyer_ids(session)
        text = (
            "⚠️ CRM'da to'lov kartasi o'zgartirildi.\n"
            f"Avval: {old_tail} ({old_holder})\n"
            f"Endi: {new_tail} ({result.card_holder})\n\n"
            "Agar buni siz qilmagan bo'lsangiz, darhol CRM parolini almashtiring "
            "va \"Barcha qurilmalardan chiqish\" tugmasini bosing."
        )
        if recipients:
            background_tasks.add_task(_alert_card_change, recipients, text)
    return result

