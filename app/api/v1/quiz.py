"""Admin API for the test engine: question bank, CSV import, 'Xato savol' reports, stats."""

import csv
import io
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.quiz import (
    REPORT_OPEN,
    QuizAnswer,
    QuizQuestion,
    QuizQuestionReport,
    QuizSession,
)
from app.db.session import get_db_session
from app.services import quiz_service

router = APIRouter(prefix="/quiz", tags=["quiz"])
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]

MAX_IMPORT_ROWS = 2000
CSV_COLUMNS = (
    "subject", "topic", "question", "option_a", "option_b", "option_c", "option_d",
    "correct_option", "explanation", "source", "lex_url", "difficulty",
)


class QuestionIn(BaseModel):
    subject: str = Field(min_length=1, max_length=100)
    topic: str | None = Field(default=None, max_length=150)
    question: str = Field(min_length=5)
    option_a: str = Field(min_length=1, max_length=500)
    option_b: str = Field(min_length=1, max_length=500)
    option_c: str = Field(min_length=1, max_length=500)
    option_d: str = Field(min_length=1, max_length=500)
    correct_option: Literal["A", "B", "C", "D"]
    explanation: str = Field(min_length=1)
    source: str = Field(min_length=1, max_length=255)  # required: no question without a legal source
    lex_url: str | None = None
    difficulty: int = Field(default=1, ge=1, le=3)
    is_active: bool = True


class ImportIn(BaseModel):
    csv_text: str = Field(min_length=1)


class ReportUpdate(BaseModel):
    status: Literal["open", "resolved", "dismissed"]


def serialize_question(q: QuizQuestion, open_reports: int = 0) -> dict[str, Any]:
    return {
        "id": q.id,
        "subject": q.subject,
        "topic": q.topic,
        "question": q.question,
        "option_a": q.option_a,
        "option_b": q.option_b,
        "option_c": q.option_c,
        "option_d": q.option_d,
        "correct_option": q.correct_option,
        "explanation": q.explanation,
        "source": q.source,
        "lex_url": q.lex_url,
        "difficulty": q.difficulty,
        "is_active": q.is_active,
        "times_answered": q.times_answered,
        "times_correct": q.times_correct,
        "open_reports": open_reports,
    }


async def _open_report_counts(session: AsyncSession) -> dict[int, int]:
    stmt = (
        select(QuizQuestionReport.question_id, func.count(QuizQuestionReport.id))
        .where(QuizQuestionReport.status == REPORT_OPEN)
        .group_by(QuizQuestionReport.question_id)
    )
    return {int(q): int(n) for q, n in (await session.execute(stmt)).all()}


async def _get_question(session: AsyncSession, question_id: int) -> QuizQuestion:
    question = await session.get(QuizQuestion, question_id)
    if question is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Savol topilmadi")
    return question


@router.get("/questions")
async def list_questions(
    session: SessionDep,
    subject: str | None = None,
    active: bool | None = None,
) -> list[dict[str, Any]]:
    reports = await _open_report_counts(session)
    questions = await quiz_service.list_questions(session, subject, active)
    return [serialize_question(q, reports.get(q.id, 0)) for q in questions]


@router.post("/questions", status_code=status.HTTP_201_CREATED)
async def create_question(payload: QuestionIn, session: SessionDep) -> dict[str, Any]:
    question = QuizQuestion(**payload.model_dump())
    session.add(question)
    await session.commit()
    await session.refresh(question)
    return serialize_question(question)


@router.put("/questions/{question_id}")
async def update_question(question_id: int, payload: QuestionIn, session: SessionDep) -> dict[str, Any]:
    question = await _get_question(session, question_id)
    for key, value in payload.model_dump().items():
        setattr(question, key, value)
    await session.commit()
    return serialize_question(question, (await _open_report_counts(session)).get(question.id, 0))


@router.delete("/questions/{question_id}")
async def delete_question(question_id: int, session: SessionDep) -> dict[str, bool]:
    await session.delete(await _get_question(session, question_id))
    await session.commit()
    return {"ok": True}


def parse_csv(csv_text: str) -> tuple[list[QuestionIn], list[str]]:
    """Validate CSV rows; returns (valid questions, human-readable row errors)."""
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("﻿")))
    missing = [c for c in CSV_COLUMNS if c not in (reader.fieldnames or []) and c not in ("topic", "lex_url", "difficulty")]
    if missing:
        return [], [f"Ustunlar yetishmaydi: {', '.join(missing)}"]
    valid: list[QuestionIn] = []
    errors: list[str] = []
    for line_no, row in enumerate(reader, start=2):
        if line_no - 1 > MAX_IMPORT_ROWS:
            errors.append(f"{MAX_IMPORT_ROWS} qatordan ortig'i o'tkazib yuborildi")
            break
        data: dict[str, Any] = {k: (v or "").strip() for k, v in row.items() if k in CSV_COLUMNS}
        data["correct_option"] = str(data.get("correct_option", "")).upper()
        data["topic"] = data.get("topic") or None
        data["lex_url"] = data.get("lex_url") or None
        raw_difficulty = str(data.pop("difficulty", "") or "1")
        data["difficulty"] = int(raw_difficulty) if raw_difficulty.isdigit() else 0
        try:
            valid.append(QuestionIn(**data))
        except ValidationError as e:
            fields = ", ".join(str(err["loc"][0]) for err in e.errors() if err.get("loc"))
            errors.append(f"{line_no}-qator: noto'g'ri maydon(lar): {fields}")
    return valid, errors


@router.post("/questions/import")
async def import_questions(payload: ImportIn, session: SessionDep) -> dict[str, Any]:
    valid, errors = parse_csv(payload.csv_text)
    for item in valid:
        session.add(QuizQuestion(**item.model_dump()))
    await session.commit()
    return {"created": len(valid), "errors": errors}


@router.get("/reports")
async def list_reports(
    session: SessionDep,
    report_status: Annotated[Literal["open", "resolved", "dismissed"] | None, Query(alias="status")] = "open",
) -> list[dict[str, Any]]:
    stmt = (
        select(QuizQuestionReport, QuizQuestion)
        .join(QuizQuestion, QuizQuestion.id == QuizQuestionReport.question_id)
        .order_by(QuizQuestionReport.id.desc())
        .limit(300)
    )
    if report_status:
        stmt = stmt.where(QuizQuestionReport.status == report_status)
    rows = (await session.execute(stmt)).all()
    return [
        {
            "id": report.id,
            "status": report.status,
            "comment": report.comment,
            "created_at": report.created_at.isoformat() if report.created_at else None,
            "question": serialize_question(question),
        }
        for report, question in rows
    ]


@router.patch("/reports/{report_id}")
async def update_report(report_id: int, payload: ReportUpdate, session: SessionDep) -> dict[str, Any]:
    report = await session.get(QuizQuestionReport, report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shikoyat topilmadi")
    report.status = payload.status
    await session.commit()
    return {"id": report.id, "status": report.status}


@router.get("/stats")
async def quiz_stats(session: SessionDep) -> dict[str, Any]:
    async def count(stmt: Any) -> int:
        return int((await session.execute(stmt)).scalar_one())

    return {
        "questions": await count(select(func.count(QuizQuestion.id))),
        "active_questions": await count(
            select(func.count(QuizQuestion.id)).where(QuizQuestion.is_active.is_(True))
        ),
        "sessions": await count(select(func.count(QuizSession.id))),
        "answers": await count(select(func.count(QuizAnswer.id))),
        "open_reports": await count(
            select(func.count(QuizQuestionReport.id)).where(QuizQuestionReport.status == REPORT_OPEN)
        ),
        "subjects": [{"name": n, "count": c} for n, c in await quiz_service.subjects(session)],
        "weekly_top": [
            {"name": n, "points": p} for n, p in await quiz_service.leaderboard(session, weekly=True)
        ],
    }
