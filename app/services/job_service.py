"""Jobish (F8): posting resumes and vacancies, moderation, search, contact consent, complaints."""

import html
import re
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.jobs import (
    CONTACT_ACCEPTED,
    CONTACT_DECLINED,
    CONTACT_PENDING,
    KIND_RESUME,
    KIND_VACANCY,
    POST_ACTIVE,
    POST_CLOSED,
    POST_PENDING,
    POST_REJECTED,
    JobComplaint,
    JobContactRequest,
    JobPost,
)
from app.db.models.user import User

MAX_OPEN_POSTS = 5  # pending + active posts per user
COMPLAINTS_TO_HIDE = 3  # after this many complaints an active post goes back to moderation
PAGE_SIZE = 1

TITLE_MAX = 120
SALARY_MAX = 60
DESCRIPTION_MIN = 20
DESCRIPTION_MAX = 1500

KIND_LABELS = {KIND_RESUME: "📄 Rezyume", KIND_VACANCY: "📢 Vakansiya"}
STATUS_LABELS = {
    POST_PENDING: "⏳ Moderatsiyada",
    POST_ACTIVE: "✅ Faol",
    POST_REJECTED: "❌ Rad etilgan",
    POST_CLOSED: "🔒 Yopilgan",
}

FIELDS: tuple[str, ...] = (
    "IT va texnologiya",
    "Savdo",
    "Xizmat ko'rsatish",
    "Ta'lim",
    "Tibbiyot",
    "Qurilish",
    "Ishlab chiqarish",
    "Transport va logistika",
    "Moliya va buxgalteriya",
    "Huquq",
    "Umumiy ovqatlanish",
    "Qishloq xo'jaligi",
    "Boshqa",
)

REGIONS: tuple[str, ...] = (
    "Toshkent shahri", "Toshkent viloyati", "Andijon", "Buxoro", "Farg'ona", "Jizzax",
    "Xorazm", "Namangan", "Navoiy", "Qashqadaryo", "Qoraqalpog'iston", "Samarqand",
    "Sirdaryo", "Surxondaryo", "Masofaviy", "Boshqa davlat",
)  # fmt: skip

COMPLAINT_REASONS: dict[str, str] = {
    "prepay": "Oldindan pul so'rayapti",
    "fake": "Yolg'on yoki firibgarlik",
    "rude": "Haqoratli mazmun",
    "other": "Boshqa sabab",
}

# Asking a job seeker to pay first is forbidden (F8.3); such posts are refused before moderation.
_PREPAY_PATTERNS = (
    r"oldindan\s+(?:to['‘’`]?lov|pul)",
    r"avvaldan\s+(?:to['‘’`]?lov|pul)",
    r"garov\s+puli",
    r"ro['‘’`]?yxatdan\s+o['‘’`]?tish\s+(?:puli|haqi|uchun\s+to['‘’`]?lov)",
    r"hujjat\s+(?:puli|haqi)",
    r"предоплат",
    r"залог",
    r"оплат\w*\s+за\s+(?:оформление|обучение|регистрац)",
)
_PREPAY_RE = re.compile("|".join(_PREPAY_PATTERNS), re.IGNORECASE)


@dataclass(frozen=True)
class PostDraft:
    kind: str
    title: str
    field: str
    region: str
    salary: str
    description: str


def asks_prepayment(text: str) -> bool:
    """True if the text asks the other side to pay before getting the job."""
    return bool(_PREPAY_RE.search(text))


def clean_line(text: str, limit: int) -> str:
    """Collapse whitespace to one line and cut to ``limit`` characters."""
    return " ".join(text.split())[:limit]


async def count_open_posts(session: AsyncSession, user_id: int) -> int:
    stmt = select(func.count(JobPost.id)).where(
        JobPost.owner_user_id == user_id, JobPost.status.in_((POST_PENDING, POST_ACTIVE))
    )
    return int((await session.execute(stmt)).scalar_one())


async def create_post(session: AsyncSession, user: User, draft: PostDraft) -> JobPost | str:
    """Create a post waiting for moderation, or return an error code: "limit" / "prepay"."""
    if asks_prepayment(f"{draft.title} {draft.salary} {draft.description}"):
        return "prepay"
    if await count_open_posts(session, user.id) >= MAX_OPEN_POSTS:
        return "limit"
    post = JobPost(
        owner_user_id=user.id,
        kind=draft.kind,
        title=draft.title,
        field=draft.field,
        region=draft.region,
        salary=draft.salary,
        description=draft.description,
    )
    session.add(post)
    await session.commit()
    await session.refresh(post)
    return post


async def get_post(session: AsyncSession, post_id: int) -> JobPost | None:
    return await session.get(JobPost, post_id)


async def moderate(
    session: AsyncSession, post: JobPost, approve: bool, moderator: str, reason: str | None = None
) -> JobPost:
    post.status = POST_ACTIVE if approve else POST_REJECTED
    post.moderated_by = moderator[:255]
    post.reject_reason = None if approve else (reason or None)
    await session.commit()
    return post


async def search(
    session: AsyncSession,
    kind: str,
    viewer_id: int,
    region: str | None = None,
    field: str | None = None,
    offset: int = 0,
) -> tuple[JobPost | None, int]:
    """One active post of ``kind`` at ``offset`` (newest first) and the total count. Own posts are skipped."""
    conditions = [JobPost.kind == kind, JobPost.status == POST_ACTIVE, JobPost.owner_user_id != viewer_id]
    if region:
        conditions.append(JobPost.region == region)
    if field:
        conditions.append(JobPost.field == field)
    total = int((await session.execute(select(func.count(JobPost.id)).where(*conditions))).scalar_one())
    if total == 0 or offset >= total:
        return None, total
    stmt = (
        select(JobPost)
        .where(*conditions)
        .order_by(JobPost.id.desc())
        .offset(offset)
        .limit(PAGE_SIZE)
    )
    return (await session.execute(stmt)).scalar_one_or_none(), total


async def my_posts(session: AsyncSession, user: User) -> list[JobPost]:
    stmt = select(JobPost).where(JobPost.owner_user_id == user.id).order_by(JobPost.id.desc()).limit(20)
    return list((await session.execute(stmt)).scalars().all())


async def close_post(session: AsyncSession, user: User, post_id: int) -> bool:
    post = await session.get(JobPost, post_id)
    if post is None or post.owner_user_id != user.id or post.status == POST_CLOSED:
        return False
    post.status = POST_CLOSED
    await session.commit()
    return True


async def request_contact(
    session: AsyncSession, user: User, post_id: int
) -> tuple[str, JobContactRequest | None]:
    """Ask the post owner to open contacts. Codes: ok, not_found, own, exists."""
    post = await session.get(JobPost, post_id)
    if post is None or post.status != POST_ACTIVE:
        return "not_found", None
    if post.owner_user_id == user.id:
        return "own", None
    existing = (
        await session.execute(
            select(JobContactRequest).where(
                JobContactRequest.post_id == post_id, JobContactRequest.requester_user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return "exists", existing
    request = JobContactRequest(post_id=post_id, requester_user_id=user.id)
    session.add(request)
    await session.commit()
    await session.refresh(request)
    return "ok", request


async def answer_contact(
    session: AsyncSession, owner: User, request_id: int, accept: bool
) -> tuple[JobContactRequest, JobPost] | None:
    """The post owner accepts or declines a pending contact request."""
    request = await session.get(JobContactRequest, request_id)
    if request is None or request.status != CONTACT_PENDING:
        return None
    post = await session.get(JobPost, request.post_id)
    if post is None or post.owner_user_id != owner.id:
        return None
    request.status = CONTACT_ACCEPTED if accept else CONTACT_DECLINED
    await session.commit()
    return request, post


async def complain(session: AsyncSession, user: User, post_id: int, reason: str) -> int | None:
    """Record a complaint. Returns the post's complaint count, or None if not allowed / repeated.

    Enough complaints send an active post back to moderation.
    """
    post = await session.get(JobPost, post_id)
    if post is None or post.owner_user_id == user.id or reason not in COMPLAINT_REASONS:
        return None
    exists = (
        await session.execute(
            select(JobComplaint.id).where(JobComplaint.post_id == post_id, JobComplaint.reporter_user_id == user.id)
        )
    ).scalar_one_or_none()
    if exists is not None:
        return None
    session.add(JobComplaint(post_id=post_id, reporter_user_id=user.id, reason=reason))
    await session.flush()
    count = int(
        (await session.execute(select(func.count(JobComplaint.id)).where(JobComplaint.post_id == post_id))).scalar_one()
    )
    if (reason == "prepay" or count >= COMPLAINTS_TO_HIDE) and post.status == POST_ACTIVE:
        post.status = POST_PENDING
    await session.commit()
    return count


def format_post(post: JobPost, with_status: bool = False) -> str:
    lines = [
        f"{KIND_LABELS.get(post.kind, post.kind)} · <b>{html.escape(post.title)}</b>",
        f"🏷 Soha: {html.escape(post.field)}",
        f"📍 Hudud: {html.escape(post.region)}",
        f"💵 {'Kutilayotgan maosh' if post.kind == KIND_RESUME else 'Maosh'}: {html.escape(post.salary)}",
        "",
        html.escape(post.description),
    ]
    if with_status:
        lines.append("")
        lines.append(f"Holat: {STATUS_LABELS.get(post.status, post.status)}")
        if post.status == POST_REJECTED and post.reject_reason:
            lines.append(f"Sabab: {html.escape(post.reject_reason)}")
    return "\n".join(lines)


def contact_line(user: User) -> str:
    name = html.escape(user.full_name or "Foydalanuvchi")
    phone = html.escape(user.phone_number or "—")
    return f'<a href="tg://user?id={user.telegram_id}">{name}</a>, tel: {phone}'
