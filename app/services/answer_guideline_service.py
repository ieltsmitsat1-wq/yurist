"""Store lawyer corrections (/sozlash) and turn them into a prompt block for the AI.

Every channel (Telegram, Telegram Business, groups, Instagram) calls
LLMService.analyze_legal_inquiry, which asks this module for the current block.
The block is cached in memory and refreshed on every change, so a new correction
is used by the very next answer.
"""

import logging
import time

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.answer_guideline import AnswerGuideline

logger = logging.getLogger(__name__)

MAX_GUIDELINES_IN_PROMPT = 20
MAX_FIELD_CHARS = 600
_CACHE_TTL_SECONDS = 300.0

_cache_block: str | None = None
_cache_loaded_at: float = 0.0


def _clip(text: str, limit: int = MAX_FIELD_CHARS) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def build_guidelines_block(guidelines: list[AnswerGuideline]) -> str | None:
    """Format active corrections, newest first, for the system prompt."""
    if not guidelines:
        return None
    parts = []
    for i, g in enumerate(guidelines, start=1):
        lines = [f"{i}. Yurist ko'rsatmasi: {_clip(g.instruction)}"]
        if g.question:
            lines.append(f"   (Qaysi savolda: {_clip(g.question, 300)})")
        if g.bot_answer:
            lines.append(f"   (Yoqmagan javob: {_clip(g.bot_answer, 400)})")
        parts.append("\n".join(lines))
    return "\n".join(parts)


def invalidate_cache() -> None:
    """Force the next answer to reload corrections from the database."""
    global _cache_loaded_at
    _cache_loaded_at = 0.0


async def list_active(session: AsyncSession, limit: int = MAX_GUIDELINES_IN_PROMPT) -> list[AnswerGuideline]:
    stmt = (
        select(AnswerGuideline)
        .where(AnswerGuideline.is_active.is_(True))
        .order_by(AnswerGuideline.id.desc())
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())


async def add_guideline(
    session: AsyncSession,
    instruction: str,
    question: str = "",
    bot_answer: str = "",
    telegram_id: int | None = None,
    name: str | None = None,
) -> AnswerGuideline:
    guideline = AnswerGuideline(
        instruction=instruction.strip(),
        question=question.strip(),
        bot_answer=bot_answer.strip(),
        created_by_telegram_id=telegram_id,
        created_by_name=name,
    )
    session.add(guideline)
    await session.commit()
    await session.refresh(guideline)
    invalidate_cache()
    logger.info("Lawyer %s added answer guideline #%d", telegram_id, guideline.id)
    return guideline


async def deactivate_guideline(session: AsyncSession, guideline_id: int) -> bool:
    guideline = await session.get(AnswerGuideline, guideline_id)
    if guideline is None or not guideline.is_active:
        return False
    guideline.is_active = False
    await session.commit()
    invalidate_cache()
    return True


async def get_prompt_block() -> str | None:
    """Cached prompt block of active corrections; never raises (answers must not fail)."""
    global _cache_block, _cache_loaded_at
    if _cache_loaded_at and time.monotonic() - _cache_loaded_at < _CACHE_TTL_SECONDS:
        return _cache_block
    try:
        from app.db.session import AsyncSessionLocal

        async with AsyncSessionLocal() as session:
            _cache_block = build_guidelines_block(await list_active(session))
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not load answer guidelines: %s", e)
        _cache_block = None
    _cache_loaded_at = time.monotonic()
    return _cache_block
