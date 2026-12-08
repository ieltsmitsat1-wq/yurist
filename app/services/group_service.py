"""Group mode (F17): answers in groups on mention / reply / /savol, and links to HR companies and teacher groups.

Group answers never use the asker's private chat history (F18.3): a group is a public place.
"""

import html
import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.group_chat import LINK_HR, LINK_KINDS, LINK_TEACHER, BotGroup, BotGroupLink
from app.db.models.hr import ROLE_MANAGER, HrCompany, HrEmployee
from app.db.models.inquiry import Inquiry
from app.db.models.teacher import TeacherGroup, TeacherHomework, TeacherProfile
from app.db.models.user import User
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


def format_answer(text: str) -> str:
    """Model markdown bold to HTML, cut to one Telegram message."""
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", text)
    if len(cleaned) > ANSWER_MAX_CHARS:
        cleaned = cleaned[: ANSWER_MAX_CHARS - 1].rsplit("\n", 1)[0] + "…"
    return cleaned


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
    """A group became a supergroup: keep its record and links under the new id."""
    group = await get_group(session, old_chat_id)
    if group is not None and await get_group(session, new_chat_id) is None:
        group.chat_id = new_chat_id
    res = await session.execute(select(BotGroupLink).where(BotGroupLink.chat_id == old_chat_id))
    for link in res.scalars().all():
        link.chat_id = new_chat_id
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
    rag_context = await service.rag.search_relevant_laws(question, session=session, limit=3)
    examples = await service.get_approved_response_examples(session, question, user.language)
    analysis = await service.llm.analyze_legal_inquiry(
        question=question,
        language=user.language,
        rag_context=rag_context,
        conversation_history=None,
        approved_response_examples=examples,
    )
    if analysis.is_legal_case:
        await UserService.decrement_question(session, user)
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


# ---------------------------------------------------------------- links


@dataclass(frozen=True)
class LinkTarget:
    kind: str
    ref_id: int
    label: str


async def link_targets(session: AsyncSession, user: User) -> list[LinkTarget]:
    """What this user may link a group to: companies they manage and their own teacher groups."""
    targets: list[LinkTarget] = []
    companies = await session.execute(
        select(HrCompany)
        .join(HrEmployee, HrEmployee.company_id == HrCompany.id)
        .where(HrEmployee.user_id == user.id, HrEmployee.role == ROLE_MANAGER, HrEmployee.is_active.is_(True))
        .order_by(HrCompany.id)
    )
    targets += [LinkTarget(LINK_HR, c.id, f"🏢 {c.name}") for c in companies.scalars().all()]
    groups = await session.execute(
        select(TeacherGroup)
        .join(TeacherProfile, TeacherProfile.id == TeacherGroup.teacher_id)
        .where(TeacherProfile.user_id == user.id, TeacherGroup.is_active.is_(True))
        .order_by(TeacherGroup.id)
    )
    targets += [LinkTarget(LINK_TEACHER, g.id, f"🎓 {g.name}") for g in groups.scalars().all()]
    return targets


async def link_chat(session: AsyncSession, chat_id: int, user: User, kind: str, ref_id: int) -> LinkTarget | None:
    """Link the chat to a company / teacher group the user controls (replacing a link of the same kind)."""
    if kind not in LINK_KINDS:
        return None
    target = next((t for t in await link_targets(session, user) if t.kind == kind and t.ref_id == ref_id), None)
    if target is None:
        return None
    res = await session.execute(
        select(BotGroupLink).where(BotGroupLink.chat_id == chat_id, BotGroupLink.kind == kind)
    )
    link = res.scalar_one_or_none()
    if link is None:
        link = BotGroupLink(chat_id=chat_id, kind=kind, ref_id=ref_id, linked_by_user_id=user.id)
        session.add(link)
    else:
        link.ref_id = ref_id
        link.linked_by_user_id = user.id
    await session.commit()
    return target


async def unlink_chat(session: AsyncSession, chat_id: int) -> int:
    """Remove every link of the chat (group admins only — checked by the handler)."""
    res = await session.execute(delete(BotGroupLink).where(BotGroupLink.chat_id == chat_id))
    await session.commit()
    return int(getattr(res, "rowcount", 0) or 0)


async def chat_links(session: AsyncSession, chat_id: int) -> list[BotGroupLink]:
    res = await session.execute(select(BotGroupLink).where(BotGroupLink.chat_id == chat_id).order_by(BotGroupLink.kind))
    return list(res.scalars().all())


async def linked_chat_ids(session: AsyncSession, kind: str, ref_id: int) -> list[int]:
    """Active Telegram groups linked to this company / teacher group — for posting reports there."""
    res = await session.execute(
        select(BotGroupLink.chat_id)
        .join(BotGroup, BotGroup.chat_id == BotGroupLink.chat_id)
        .where(BotGroupLink.kind == kind, BotGroupLink.ref_id == ref_id, BotGroup.is_active.is_(True))
    )
    return list(res.scalars().all())


async def latest_homework(session: AsyncSession, chat_id: int) -> tuple[TeacherGroup, TeacherHomework | None] | None:
    """The teacher group linked to this chat and its newest homework (None if the chat has no teacher link)."""
    res = await session.execute(
        select(BotGroupLink.ref_id).where(BotGroupLink.chat_id == chat_id, BotGroupLink.kind == LINK_TEACHER)
    )
    ref_id = res.scalar_one_or_none()
    if ref_id is None:
        return None
    group = await session.get(TeacherGroup, ref_id)
    if group is None:
        return None
    hw = await session.execute(
        select(TeacherHomework)
        .where(TeacherHomework.group_id == group.id)
        .order_by(TeacherHomework.id.desc())
        .limit(1)
    )
    return group, hw.scalar_one_or_none()


def format_homework(group: TeacherGroup, homework: TeacherHomework | None) -> str:
    title = f"📚 <b>{html.escape(group.name)}</b> · {html.escape(group.schedule)}"
    if homework is None:
        return f"{title}\n\nHozircha uy vazifasi berilmagan."
    when = homework.created_at.strftime("%d.%m.%Y") if homework.created_at else ""
    return f"{title}\n\n📝 <b>Uy vazifasi</b> {when}\n{html.escape(homework.text)}"


async def describe_links(session: AsyncSession, chat_id: int) -> list[str]:
    lines: list[str] = []
    for link in await chat_links(session, chat_id):
        if link.kind == LINK_HR:
            company = await session.get(HrCompany, link.ref_id)
            if company is not None:
                lines.append(f"🏢 {html.escape(company.name)} — kunlik davomat hisoboti shu guruhga ham keladi")
        elif link.kind == LINK_TEACHER:
            group = await session.get(TeacherGroup, link.ref_id)
            if group is not None:
                lines.append(f"🎓 {html.escape(group.name)} — /vazifa oxirgi uy vazifasini ko'rsatadi")
    return lines
