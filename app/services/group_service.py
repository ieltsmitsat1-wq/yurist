"""Group mode (F17): answers in groups on mention / reply / /savol.

Group answers never use the asker's private chat history (F18.3): a group is a public place.
"""

import logging
import re
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.group_chat import BotGroup
from app.db.models.inquiry import Inquiry
from app.db.models.user import User
from app.services.ai.law_sources import pick_sources
from app.services.ai.llm_client import LegalAnalysisResult
from app.services.inquiry_service import InquiryService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

DAILY_GROUP_LIMIT = 30
QUESTION_MIN_CHARS = 6
QUESTION_MAX_CHARS = 1500
ANSWER_MAX_CHARS = 3900
GROUP_CHAT_TYPES = ("group", "supergroup")


# ---------------------------------------------------------------- addressing


def extract_question(text: str, bot_username: str, replied_to_bot: bool = False) -> str | None:
    """The question if the message is addressed to the bot (``@bot`` mention or a reply to it), else None."""
    mention = re.compile(rf"@{re.escape(bot_username)}\b", re.IGNORECASE) if bot_username else None
    mentioned = bool(mention and mention.search(text))
    if not (mentioned or replied_to_bot):
        return None
    question = mention.sub(" ", text) if mention else text
    return " ".join(question.split())[:QUESTION_MAX_CHARS]


def format_answer(text: str, footer: str = "") -> str:
    """Model markdown bold to HTML, cut to one Telegram message; ``footer`` (sources) is kept whole."""
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", text)
    room = ANSWER_MAX_CHARS - (len(footer) + 2 if footer else 0)
    if len(cleaned) > room:
        cleaned = cleaned[: room - 1].rsplit("\n", 1)[0] + "…"
    return f"{cleaned}\n\n{footer}" if footer else cleaned


# ---------------------------------------------------------------- groups


async def get_group(session: AsyncSession, chat_id: int) -> BotGroup | None:
    res = await session.execute(select(BotGroup).where(BotGroup.chat_id == chat_id))
    return res.scalar_one_or_none()


async def register_group(
    session: AsyncSession, chat_id: int, title: str | None, added_by: int | None = None
) -> BotGroup:
    """Create or re-activate the group record."""
    group = await get_group(session, chat_id)
    if group is None:
        group = BotGroup(chat_id=chat_id, title=(title or "")[:255], added_by_telegram_id=added_by)
        session.add(group)
    else:
        group.is_active = True
        group.title = (title or group.title)[:255]
        if added_by is not None:
            group.added_by_telegram_id = added_by
    await session.commit()
    return group


async def mark_left(session: AsyncSession, chat_id: int) -> None:
    group = await get_group(session, chat_id)
    if group is not None:
        group.is_active = False
        await session.commit()


async def migrate_chat(session: AsyncSession, old_chat_id: int, new_chat_id: int) -> None:
    """A group became a supergroup: keep its record under the new id."""
    group = await get_group(session, old_chat_id)
    if group is not None and await get_group(session, new_chat_id) is None:
        group.chat_id = new_chat_id
    await session.commit()


async def set_answers_enabled(session: AsyncSession, group: BotGroup, enabled: bool) -> None:
    group.answers_enabled = enabled
    await session.commit()


async def take_answer_slot(session: AsyncSession, group: BotGroup, today: date) -> bool:
    """Count one AI answer against the group's daily cap; False when the cap is reached."""
    if group.answered_on != today:
        group.answered_on = today
        group.answered_count = 0
    if group.answered_count >= DAILY_GROUP_LIMIT:
        return False
    group.answered_count += 1
    await session.commit()
    return True


# ---------------------------------------------------------------- answers


async def answer_question(
    session: AsyncSession, user: User, question: str, service: InquiryService
) -> LegalAnalysisResult:
    """RAG + LLM answer without private history; counts a question like a private one and logs an Inquiry."""
    rag_context, sources = await service.rag.search_with_sources(question, session=session, limit=3)
    examples = await service.get_approved_response_examples(session, question, user.language)
    analysis = await service.llm.analyze_legal_inquiry(
        question=question,
        language=user.language,
        rag_context=rag_context,
        conversation_history=None,
        approved_response_examples=examples,
    )
    if analysis.is_legal_case and not analysis.urgent:
        await UserService.decrement_question(session, user)
        analysis.sources = pick_sources(analysis.response_text, sources)
    session.add(
        Inquiry(
            user_id=user.id,
            channel="telegram_group",
            question_text=question,
            risk_level=analysis.risk_level,
            risk_score=analysis.risk_score,
            ai_draft_response=analysis.response_text,
            ai_upsell_offer=analysis.upsell_offer,
            final_response=analysis.response_text,
            status="answered",
            answered_at=datetime.now(UTC),
        )
    )
    await session.commit()
    return analysis
