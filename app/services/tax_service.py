"""TZ F10 tax advisor data: categories, regions, profile, daily free limit."""

from datetime import UTC, datetime, time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.tax import TaxProfile, TaxQuestion
from app.services.quiz_service import TASHKENT_TZ

FREE_DAILY_QUESTIONS = 3  # TZ 5A.5: free tier, 3 questions a day
MIN_AGE, MAX_AGE = 14, 100

CATEGORIES: dict[str, dict[str, str]] = {
    "company": {"uz": "🏢 Korxona va xodimlar solig'i", "ru": "🏢 Налоги предприятия и сотрудников"},
    "self": {"uz": "🧾 YaTT yoki o'zini o'zi band qilgan", "ru": "🧾 ИП или самозанятый"},
    "person": {"uz": "👤 Jismoniy shaxslar solig'i", "ru": "👤 Налоги физических лиц"},
}

# TZ 3.9: the 14 options of the profile form.
REGIONS: tuple[str, ...] = (
    "Toshkent shahri",
    "Toshkent viloyati",
    "Samarqand",
    "Buxoro",
    "Andijon",
    "Farg'ona",
    "Namangan",
    "Qashqadaryo",
    "Surxondaryo",
    "Xorazm",
    "Navoiy",
    "Jizzax",
    "Sirdaryo",
    "Qoraqalpog'iston",
    "Boshqa davlat",
)


def parse_age(raw: str) -> int | None:
    raw = raw.strip()
    if not raw.isdigit():
        return None
    age = int(raw)
    return age if MIN_AGE <= age <= MAX_AGE else None


async def get_profile(session: AsyncSession, user_id: int) -> TaxProfile | None:
    return (
        await session.execute(select(TaxProfile).where(TaxProfile.user_id == user_id))
    ).scalar_one_or_none()


async def save_profile(session: AsyncSession, user_id: int, age: int, region: str) -> TaxProfile:
    if region not in REGIONS:
        raise ValueError("Unknown region")
    profile = await get_profile(session, user_id)
    if profile is None:
        profile = TaxProfile(user_id=user_id, age=age, region=region)
        session.add(profile)
    else:
        profile.age, profile.region = age, region
    await session.commit()
    return profile


def _today_start(now: datetime | None = None) -> datetime:
    local = (now or datetime.now(UTC)).astimezone(TASHKENT_TZ).date()
    return datetime.combine(local, time.min, tzinfo=TASHKENT_TZ)


async def questions_today(session: AsyncSession, user_id: int, now: datetime | None = None) -> int:
    since = _today_start(now)
    rows = (
        await session.execute(
            select(TaxQuestion.created_at)
            .where(TaxQuestion.user_id == user_id)
            .order_by(TaxQuestion.id.desc())
            .limit(FREE_DAILY_QUESTIONS + 5)
        )
    ).scalars().all()
    return sum(1 for c in rows if (c if c.tzinfo else c.replace(tzinfo=UTC)) >= since)


def questions_left(used: int, unlimited: bool) -> int | None:
    return None if unlimited else max(0, FREE_DAILY_QUESTIONS - used)


async def log_question(
    session: AsyncSession, user_id: int, category: str, question: str, answer: str | None
) -> TaxQuestion:
    row = TaxQuestion(user_id=user_id, category=category, question=question[:4000], answer=answer)
    session.add(row)
    await session.commit()
    return row
