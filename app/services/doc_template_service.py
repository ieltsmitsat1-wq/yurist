"""Read access to the free document templates shown in the bot."""

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.doc_template import DocTemplate

# shortcut: keyword guess for bulk uploads without a category, the admin fixes misses in the CRM.
CATEGORY_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("Meros", ("meros", "vasiyat", "majburiy ulush")),
    (
        "Mehnat huquqi",
        ("ishga", "ish haqi", "ish beruvchi", "xodim", "intizomiy", "mehnat", "progul",
         "kamsitish", "komissiya", "hisob-kitob", "bekor qilish asosini"),
    ),
    ("Oila huquqi", ("aliment", "nikoh", "farzand", "ota-ona", "otalik", "bobo", "vasiylik", "mol-mulkni bo'lish")),
    ("Uy-joy", ("uy-joy",)),
    ("Ma'muriy", ("ma'muriy",)),
]
DEFAULT_CATEGORY = "Fuqarolik huquqi"


def guess_category(title: str) -> str:
    """Best-effort category from the template title."""
    low = title.lower().replace("’", "'").replace("‘", "'")
    # keywords match from a word start: "chiqarish haqida" must not read as "ish haqi"
    return next(
        (cat for cat, words in CATEGORY_KEYWORDS if any(re.search(rf"\b{re.escape(w)}", low) for w in words)),
        DEFAULT_CATEGORY,
    )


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
    async def file_data(session: AsyncSession, template_id: int) -> bytes | None:
        """The uploaded original file (deferred column, so it is fetched only when sent)."""
        stmt = select(DocTemplate.file_data).where(DocTemplate.id == template_id)
        return (await session.execute(stmt)).scalar_one_or_none()

    @staticmethod
    def categories(templates: list[DocTemplate]) -> list[str]:
        """Distinct Uzbek category keys in the order their first template appears."""
        return list(dict.fromkeys(t.category_uz for t in templates))
