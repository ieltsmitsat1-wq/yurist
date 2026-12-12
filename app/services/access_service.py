"""Service for managing system access, lawyers, groups, and admin privileges."""

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.system_access import SystemAccess

logger = logging.getLogger(__name__)

# Team roles that can be given to a person from the inbox ("group" is for Telegram groups only)
TEAM_ROLES = ("lawyer", "admin")


class AccessService:
    """Manages role-based access for multiple lawyers, notification groups, and admin users."""

    @staticmethod
    def env_admin_ids() -> set[int]:
        """Admin Telegram IDs from ADMIN_TELEGRAM_IDS."""
        return {
            int(item.strip())
            for item in (settings.ADMIN_TELEGRAM_IDS or "").split(",")
            if item.strip().lstrip("-").isdigit()
        }

    @classmethod
    async def _ids_without_row(cls, session: AsyncSession, ids: set[int]) -> set[int]:
        """The env-configured IDs that have no system_access row.

        A row (any role, active or not) is the admin's explicit decision for that person,
        so the .env fallback only applies to people nobody has set a role for.
        """
        if not ids:
            return set()
        res = await session.execute(select(SystemAccess.telegram_id).where(SystemAccess.telegram_id.in_(ids)))
        return ids - set(res.scalars().all())

    @classmethod
    async def get_active_lawyer_ids(cls, session: AsyncSession) -> set[int]:
        """Return all active lawyer Telegram IDs, plus the .env lawyer when no row overrides it."""
        stmt = select(SystemAccess.telegram_id).where(
            SystemAccess.role == "lawyer",
            SystemAccess.is_active.is_(True),
        )
        res = await session.execute(stmt)
        lawyer_ids = {tg_id for tg_id in res.scalars().all() if tg_id is not None}

        if settings.LAWYER_TELEGRAM_ID:
            lawyer_ids |= await cls._ids_without_row(session, {int(settings.LAWYER_TELEGRAM_ID)})

        return lawyer_ids

    @classmethod
    async def get_active_admin_ids(cls, session: AsyncSession) -> set[int]:
        """Return all active admin Telegram IDs, plus .env admins that no row overrides."""
        stmt = select(SystemAccess.telegram_id).where(
            SystemAccess.role == "admin",
            SystemAccess.is_active.is_(True),
        )
        res = await session.execute(stmt)
        admin_ids = {tg_id for tg_id in res.scalars().all() if tg_id is not None}

        admin_ids |= await cls._ids_without_row(session, cls.env_admin_ids())
        return admin_ids

    @classmethod
    async def get_active_group_ids(cls, session: AsyncSession) -> list[int]:
        """Return all active notification group Telegram IDs, including configured fallback."""
        stmt = select(SystemAccess.telegram_id).where(
            SystemAccess.role == "group",
            SystemAccess.is_active.is_(True),
        )
        res = await session.execute(stmt)
        group_ids = [tg_id for tg_id in res.scalars().all() if tg_id is not None]

        if settings.ADMIN_GROUP_ID and settings.ADMIN_GROUP_ID not in group_ids:
            group_ids.append(settings.ADMIN_GROUP_ID)

        return group_ids

    @classmethod
    async def is_lawyer(cls, session: AsyncSession, telegram_id: int) -> bool:
        """Check if telegram_id belongs to an active lawyer."""
        lawyer_ids = await cls.get_active_lawyer_ids(session)
        return telegram_id in lawyer_ids

    @classmethod
    async def is_staff(cls, session: AsyncSession, telegram_id: int) -> bool:
        """Lawyer or admin: admins rank above lawyers, so they get every lawyer perk too."""
        if await cls.is_lawyer(session, telegram_id):
            return True
        return telegram_id in await cls.get_active_admin_ids(session)

    @classmethod
    async def get_all(
        cls, session: AsyncSession, role: str | None = None
    ) -> list[SystemAccess]:
        """Fetch all system access records, optionally filtered by role."""
        stmt = select(SystemAccess).order_by(SystemAccess.id.asc())
        if role:
            stmt = stmt.where(SystemAccess.role == role)
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @classmethod
    async def get_by_id(cls, session: AsyncSession, access_id: int) -> SystemAccess | None:
        """Fetch system access record by ID."""
        stmt = select(SystemAccess).where(SystemAccess.id == access_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @classmethod
    async def get_by_telegram_id(
        cls, session: AsyncSession, telegram_id: int
    ) -> SystemAccess | None:
        """Fetch system access record by Telegram ID."""
        stmt = select(SystemAccess).where(SystemAccess.telegram_id == telegram_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @classmethod
    async def get_topic_destinations(
        cls, session: AsyncSession, topic_type: str
    ) -> list[tuple[int, int]]:
        """Return list of (group_telegram_id, thread_id) for active groups with configured topic.

        topic_type can be 'lead', 'contact', or 'payment'.
        """
        if topic_type == "lead":
            col = SystemAccess.lead_topic_id
        elif topic_type == "contact":
            col = SystemAccess.contact_topic_id
        elif topic_type == "payment":
            col = SystemAccess.payment_topic_id
        else:
            return []

        stmt = select(SystemAccess.telegram_id, col).where(
            SystemAccess.role == "group",
            SystemAccess.is_active.is_(True),
            col.is_not(None),
        )
        res = await session.execute(stmt)
        return [(row[0], int(row[1])) for row in res.all() if row[0] is not None and row[1] is not None]

    @classmethod
    async def get_by_instagram_id(
        cls, session: AsyncSession, instagram_id: str
    ) -> SystemAccess | None:
        """Fetch system access record by Instagram-scoped user ID."""
        stmt = select(SystemAccess).where(SystemAccess.instagram_id == instagram_id)
        res = await session.execute(stmt)
        return res.scalar_one_or_none()

    @classmethod
    async def get_active_instagram_role(
        cls, session: AsyncSession, instagram_id: str
    ) -> str | None:
        """Return the active team role (lawyer/admin) of an Instagram user, or None for clients."""
        access = await cls.get_by_instagram_id(session, instagram_id)
        if access is None or not access.is_active:
            return None
        return access.role

    @classmethod
    async def set_instagram_role(
        cls,
        session: AsyncSession,
        instagram_id: str,
        role: str | None,
        name: str,
    ) -> SystemAccess | None:
        """Assign, change or remove (role=None) the team role of an Instagram user."""
        if role is not None and role not in TEAM_ROLES:
            raise ValueError(f"Instagram uchun rol faqat {', '.join(TEAM_ROLES)} bo'lishi mumkin")

        access = await cls.get_by_instagram_id(session, instagram_id)
        if role is None:
            if access is not None:
                await session.delete(access)
                await session.commit()
            return None

        if access is None:
            access = SystemAccess(instagram_id=instagram_id, role=role, name=name or "Instagram", is_active=True)
            session.add(access)
        else:
            access.role = role
            access.is_active = True
            if name:
                access.name = name
        await session.commit()
        await session.refresh(access)
        logger.info("Set Instagram role: InstagramID=%s, Role=%s", instagram_id, role)
        return access

    @classmethod
    async def set_telegram_role(
        cls,
        session: AsyncSession,
        telegram_id: int,
        role: str | None,
        name: str,
    ) -> SystemAccess | None:
        """Assign, change or remove (role=None) the team role of a Telegram user."""
        if role is not None and role not in TEAM_ROLES:
            raise ValueError(f"Rol faqat {', '.join(TEAM_ROLES)} bo'lishi mumkin")

        access = await cls.get_by_telegram_id(session, telegram_id)
        if access is not None and access.role == "group":
            raise ValueError("Bu Telegram ID bildirishnoma guruhi sifatida ro'yxatda turibdi")

        env_staff = {int(settings.LAWYER_TELEGRAM_ID or 0)} | cls.env_admin_ids()
        result: SystemAccess | None = None
        if role is None:
            if access is not None and access.instagram_id:
                # The same row also holds an Instagram role: detach only the Telegram side
                access.telegram_id = None
                access = None
                await session.flush()  # free the telegram_id before a new row may take it
            if telegram_id in env_staff:
                # Without a row the .env fallback would make them staff again: keep an inactive one
                if access is None:
                    session.add(SystemAccess(telegram_id=telegram_id, role="lawyer", name=name or "Telegram",
                                             is_active=False, description="Mijoz (.env rolidan chiqarilgan)"))
                else:
                    access.is_active = False
            elif access is not None:
                await session.delete(access)
        elif access is None:
            result = SystemAccess(telegram_id=telegram_id, role=role, name=name or "Telegram", is_active=True)
            session.add(result)
        else:
            access.role = role
            access.is_active = True
            if name:
                access.name = name
            result = access
        await session.commit()

        # Keep the User row's staff perks (unlimited questions) in step with the role
        from app.services.user_service import UserService

        await UserService.sync_lawyer_status(
            session, telegram_id, is_active_lawyer=await cls.is_staff(session, telegram_id)
        )
        if result is not None:
            await session.refresh(result)
        logger.info("Set Telegram role: TelegramID=%s, Role=%s", telegram_id, role)
        return result

    @classmethod
    async def create(
        cls,
        session: AsyncSession,
        telegram_id: int | None,
        name: str,
        role: str = "lawyer",
        description: str | None = None,
        is_active: bool = True,
        lead_topic_id: int | None = None,
        contact_topic_id: int | None = None,
        payment_topic_id: int | None = None,
        instagram_id: str | None = None,
    ) -> SystemAccess:
        """Create new system access record keyed by a Telegram ID or an Instagram ID."""
        instagram_id = (instagram_id or "").strip() or None
        if telegram_id is None and instagram_id is None:
            raise ValueError("Telegram ID yoki Instagram ID kiritilishi shart!")
        if telegram_id is not None and await cls.get_by_telegram_id(session, telegram_id):
            raise ValueError(f"Telegram ID {telegram_id} allaqachon mavjud!")
        if instagram_id is not None and await cls.get_by_instagram_id(session, instagram_id):
            raise ValueError(f"Instagram ID {instagram_id} allaqachon mavjud!")

        access = SystemAccess(
            telegram_id=telegram_id,
            instagram_id=instagram_id,
            role=role,
            name=name,
            description=description,
            is_active=is_active,
            lead_topic_id=lead_topic_id,
            contact_topic_id=contact_topic_id,
            payment_topic_id=payment_topic_id,
        )
        session.add(access)
        await session.commit()
        await session.refresh(access)

        # Give an existing user record the staff perks (lawyer and admin alike)
        if role in TEAM_ROLES and is_active and telegram_id is not None:
            from app.services.user_service import UserService

            await UserService.sync_lawyer_status(session, telegram_id, is_active_lawyer=True)

        logger.info(
            "Created system access record: ID=%d, TelegramID=%s, Role=%s, Name=%s",
            access.id,
            access.telegram_id or access.instagram_id,
            access.role,
            access.name,
        )
        return access

    @classmethod
    async def update(
        cls,
        session: AsyncSession,
        access_id: int,
        **fields: Any,
    ) -> SystemAccess | None:
        """Update system access record."""
        access = await cls.get_by_id(session, access_id)
        if not access:
            return None

        # If telegram_id is updated, ensure uniqueness
        if fields.get("telegram_id") is not None and fields["telegram_id"] != access.telegram_id:
            existing = await cls.get_by_telegram_id(session, fields["telegram_id"])
            if existing and existing.id != access_id:
                raise ValueError(f"Telegram ID {fields['telegram_id']} boshqa yozuvda mavjud!")

        old_role = access.role
        old_tg_id = access.telegram_id

        for key, value in fields.items():
            if hasattr(access, key):
                setattr(access, key, value)

        await session.commit()
        await session.refresh(access)

        # Re-sync staff perks for everyone a staff role change may have touched
        from app.services.user_service import UserService

        if old_role in TEAM_ROLES or access.role in TEAM_ROLES:
            for tg_id in {i for i in (old_tg_id, access.telegram_id) if i is not None}:
                await UserService.sync_lawyer_status(
                    session, tg_id, is_active_lawyer=await cls.is_staff(session, tg_id)
                )

        logger.info("Updated system access record: ID=%d", access.id)
        return access

    @classmethod
    async def delete(cls, session: AsyncSession, access_id: int) -> bool:
        """Delete system access record."""
        access = await cls.get_by_id(session, access_id)
        if not access:
            return False

        tg_id = access.telegram_id
        was_staff = access.role in TEAM_ROLES

        await session.delete(access)
        await session.commit()

        if was_staff and tg_id is not None:
            from app.services.user_service import UserService

            if not await cls.is_staff(session, tg_id):
                await UserService.sync_lawyer_status(session, tg_id, is_active_lawyer=False)

        logger.info("Deleted system access record: ID=%d", access_id)
        return True

    @classmethod
    async def ensure_env_staff_rows(cls, session: AsyncSession) -> None:
        """Give .env lawyers/admins a row when they have none, so the admin panel shows their role.

        Existing rows are left alone: they hold the admin's later decision for that person.
        """
        wanted: dict[int, str] = {admin_id: "admin" for admin_id in cls.env_admin_ids() if admin_id > 0}
        if settings.LAWYER_TELEGRAM_ID:
            wanted[int(settings.LAWYER_TELEGRAM_ID)] = "lawyer"
        missing = await cls._ids_without_row(session, set(wanted))
        for telegram_id in missing:
            session.add(SystemAccess(telegram_id=telegram_id, role=wanted[telegram_id],
                                     name=".env", description=".env dan olingan", is_active=True))
        if missing:
            await session.commit()
            logger.info("Added system access rows for %d .env staff IDs", len(missing))

    @classmethod
    async def seed_default_access(cls, session: AsyncSession) -> None:
        """Automatically seed system access from environment settings if table is empty."""
        stmt = select(SystemAccess).limit(1)
        res = await session.execute(stmt)
        if res.scalar_one_or_none() is not None:
            return

        logger.info("system_access table is empty. Seeding defaults from environment...")

        if settings.LAWYER_TELEGRAM_ID:
            session.add(
                SystemAccess(
                    telegram_id=settings.LAWYER_TELEGRAM_ID,
                    role="lawyer",
                    name="Bosh Huquqshunos",
                    description="Asosiy yuridik hisob (shaxsiy biznes-ulanish va to'liq huquqlar)",
                    is_active=True,
                )
            )

        if settings.ADMIN_GROUP_ID:
            session.add(
                SystemAccess(
                    telegram_id=settings.ADMIN_GROUP_ID,
                    role="group",
                    name="Asosiy Admin Guruhi",
                    description="Yangi buyurtmalar, to'lov kvitansiyalari va SOS xabarlari yuboriladigan guruh",
                    is_active=True,
                )
            )

        if settings.ADMIN_TELEGRAM_IDS:
            for raw in settings.ADMIN_TELEGRAM_IDS.split(","):
                clean = raw.strip()
                if clean.lstrip("-").isdigit():
                    tg_id = int(clean)
                    if tg_id != settings.LAWYER_TELEGRAM_ID:
                        session.add(
                            SystemAccess(
                                telegram_id=tg_id,
                                role="admin",
                                name="Bosh Administrator",
                                description="Admin paneliga kirish va sozlash huquqi",
                                is_active=True,
                            )
                        )

        await session.commit()
        logger.info("Successfully seeded default system access records.")
