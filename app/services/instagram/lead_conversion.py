"""Skill 9: Lead Qualification & High-Ticket Conversion Skill (skill_lead_conversion).

Tracks freemium limit (3 free questions), evaluates Qualified Leads,
and triggers high-ticket consultation upsells and payment checkout links.
"""

import logging
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)


class LeadConversionSkill:
    """Manages free question limits and high-ticket service conversion funnels."""

    UPSELL_EXHAUSTED_LIMIT_UZ = (
        "3 ta bepul dastlabki yuridik tahlil yakunlandi. Masalangizni oxirigacha "
        "ko'rib chiqish uchun telefon orqali konsultatsiyaga yozilishingiz mumkin: "
        "o'zim qo'ng'iroq qilaman va vaziyatingizni birga tahlil qilamiz.\n\n"
        "Yozilmoqchi bo'lsangiz, 'To'lov' deb yozing."
    )

    UPSELL_EXHAUSTED_LIMIT_OFFICE_UZ = (
        "3 ta bepul dastlabki yuridik tahlil yakunlandi. Masalangizni oxirigacha "
        "ko'rib chiqish uchun ofisda konsultatsiyaga yozilishingiz mumkin, yuzma-yuz "
        "gaplashamiz. Ofis manzili va qabul vaqtini to'lov tasdiqlangach yuboraman.\n\n"
        "Yozilmoqchi bo'lsangiz, 'To'lov' deb yozing."
    )

    UPSELL_EXHAUSTED_LIMIT_RU = (
        "Лимит из 3 бесплатных вводных консультаций исчерпан. Чтобы разобрать "
        "ваше дело до конца, запишитесь на консультацию по телефону: я сам позвоню "
        "и мы вместе всё обсудим.\n\n"
        "Чтобы записаться, напишите 'Оплата'."
    )

    UPSELL_EXHAUSTED_LIMIT_OFFICE_RU = (
        "Лимит из 3 бесплатных вводных консультаций исчерпан. Чтобы разобрать "
        "ваше дело до конца, запишитесь на консультацию в офисе, поговорим лично. "
        "Адрес и время приёма отправлю после подтверждения оплаты.\n\n"
        "Чтобы записаться, напишите 'Оплата'."
    )

    @classmethod
    async def get_remaining_free_questions(
        cls,
        ig_user_id: str,
        redis_client: Any | None = None,
        default_limit: int = settings.FREE_QUESTIONS_LIMIT,
    ) -> int:
        """Get number of free questions left for this Instagram user."""
        if redis_client is None:
            return default_limit

        key = f"ig_free_questions:{ig_user_id}"
        val = await redis_client.get(key)
        if val is None:
            # Initialize with default limit
            await redis_client.set(key, str(default_limit), ex=86400 * 30)
            return default_limit

        try:
            return max(0, int(val))
        except ValueError:
            return 0

    @classmethod
    async def decrement_free_question(
        cls,
        ig_user_id: str,
        redis_client: Any | None = None,
    ) -> int:
        """Decrement free question balance and return updated count."""
        current = await cls.get_remaining_free_questions(ig_user_id, redis_client)
        new_count = max(0, current - 1)
        if redis_client is not None:
            key = f"ig_free_questions:{ig_user_id}"
            await redis_client.set(key, str(new_count), ex=86400 * 30)
        return new_count

    @classmethod
    def is_lead_qualified(
        cls,
        has_phone: bool,
        risk_score: int,
        interactions_count: int,
    ) -> bool:
        """Determine if client qualifies as a warm/hot lead for direct lawyer outreach."""
        # A lead is qualified if they provided their phone and have medium/high/critical risk
        if has_phone and risk_score >= 35:
            return True
        # Or engaged actively with high risk
        return bool(interactions_count >= 2 and risk_score >= 60)

    @classmethod
    def get_exhausted_limit_message(cls, is_russian: bool = False, wants_office: bool = False) -> str:
        """Return the consultation offer sent when free questions are exhausted.

        Clients who want to come in person get the office consultation, everyone
        else the phone consultation.
        """
        if is_russian:
            return cls.UPSELL_EXHAUSTED_LIMIT_OFFICE_RU if wants_office else cls.UPSELL_EXHAUSTED_LIMIT_RU
        return cls.UPSELL_EXHAUSTED_LIMIT_OFFICE_UZ if wants_office else cls.UPSELL_EXHAUSTED_LIMIT_UZ
