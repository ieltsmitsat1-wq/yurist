"""Admin CRUD for daily quiz questions (F14.2) with answer statistics."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.push import DailyQuestion
from app.db.session import get_db_session
from app.services.push_service import quiz_stats

router = APIRouter(prefix="/daily-questions", tags=["push-content"])
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


class DailyQuestionIn(BaseModel):
    law_title: str = Field(min_length=1, max_length=255)
    question: str = Field(min_length=5, max_length=1000)
    option_a: str = Field(min_length=1, max_length=500)
    option_b: str = Field(min_length=1, max_length=500)
    option_c: str = Field(min_length=1, max_length=500)
    option_d: str = Field(min_length=1, max_length=500)
    correct_option: Literal["A", "B", "C", "D"]
    explanation: str = Field(min_length=5, max_length=2000)
    source: str = Field(min_length=3, max_length=255, description="Masalan: Mehnat kodeksi, 145-modda")
    lex_url: str | None = Field(default=None, max_length=1000, pattern=r"^https://(www\.)?lex\.uz/")
    is_active: bool = True


async def _serialize(session: AsyncSession, item: DailyQuestion) -> dict[str, Any]:
    total, correct = await quiz_stats(session, item.id)
    return {
        "id": item.id,
        "law_title": item.law_title,
        "question": item.question,
        "option_a": item.option_a,
        "option_b": item.option_b,
        "option_c": item.option_c,
        "option_d": item.option_d,
        "correct_option": item.correct_option,
        "explanation": item.explanation,
        "source": item.source,
        "lex_url": item.lex_url,
        "is_active": item.is_active,
        "answers_total": total,
        "answers_correct": correct,
    }


async def _get(session: AsyncSession, question_id: int) -> DailyQuestion:
    item = (
        await session.execute(select(DailyQuestion).where(DailyQuestion.id == question_id))
    ).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Savol topilmadi")
    return item


@router.get("")
async def list_daily_questions(session: SessionDep) -> list[dict[str, Any]]:
    res = await session.execute(select(DailyQuestion).order_by(DailyQuestion.id))
    return [await _serialize(session, item) for item in res.scalars().all()]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_daily_question(payload: DailyQuestionIn, session: SessionDep) -> dict[str, Any]:
    item = DailyQuestion(**payload.model_dump())
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return await _serialize(session, item)


@router.put("/{question_id}")
async def update_daily_question(question_id: int, payload: DailyQuestionIn, session: SessionDep) -> dict[str, Any]:
    item = await _get(session, question_id)
    for key, value in payload.model_dump().items():
        setattr(item, key, value)
    await session.commit()
    return await _serialize(session, item)


@router.delete("/{question_id}")
async def delete_daily_question(question_id: int, session: SessionDep) -> dict[str, bool]:
    await session.delete(await _get(session, question_id))
    await session.commit()
    return {"ok": True}
