"""Storage of files exchanged with the user, backed by Telegram file_ids."""

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.user_document import UserDocument


class UserDocumentService:
    """Save, count and list a user's documents."""

    @staticmethod
    async def save(
        session: AsyncSession,
        user_id: int,
        direction: str,
        kind: str,
        title: str,
        file_name: str,
        telegram_file_id: str,
    ) -> UserDocument:
        doc = UserDocument(
            user_id=user_id,
            direction=direction,
            kind=kind,
            title=title[:255],
            file_name=file_name[:255],
            telegram_file_id=telegram_file_id,
        )
        session.add(doc)
        await session.commit()
        await session.refresh(doc)
        return doc

    @staticmethod
    async def count_by_direction(session: AsyncSession, user_id: int) -> dict[str, int]:
        stmt = (
            select(UserDocument.direction, func.count(UserDocument.id))
            .where(UserDocument.user_id == user_id)
            .group_by(UserDocument.direction)
        )
        rows = (await session.execute(stmt)).all()
        return {str(direction): int(count) for direction, count in rows}

    @staticmethod
    async def list_by_direction(
        session: AsyncSession, user_id: int, direction: str, limit: int = 10
    ) -> Sequence[UserDocument]:
        stmt = (
            select(UserDocument)
            .where(UserDocument.user_id == user_id, UserDocument.direction == direction)
            .order_by(UserDocument.id.desc())
            .limit(limit)
        )
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def get_for_user(
        session: AsyncSession, user_id: int, document_id: int
    ) -> UserDocument | None:
        stmt = select(UserDocument).where(
            UserDocument.id == document_id, UserDocument.user_id == user_id
        )
        return (await session.execute(stmt)).scalar_one_or_none()
