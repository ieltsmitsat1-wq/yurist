"""Read access to the free document templates shown in the bot."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.doc_template import DocTemplate


class DocTemplateService:
    @staticmethod
    async def list_active(session: AsyncSession) -> list[DocTemplate]:
        """Active templates in admin order."""
        stmt = (
            select(DocTemplate)
            .where(DocTemplate.is_active.is_(True))
            .order_by(DocTemplate.order.asc(), DocTemplate.id.asc())
        )
        return list((await session.execute(stmt)).scalars().all())

    @staticmethod
    def categories(templates: list[DocTemplate]) -> list[str]:
        """Distinct Uzbek category keys in the order their first template appears."""
        return list(dict.fromkeys(t.category_uz for t in templates))
