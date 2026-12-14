"""Admin API for the «📚 Kodekslar» section: the team's own PDF for each code edition.

When an edition has an uploaded PDF, the bot sends that file for the PDF button instead of
building one from Lex.uz. The team keeps these files up to date.
"""

import asyncio
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.services import legal_codes as lc

router = APIRouter(prefix="/legal-codes", tags=["legal-codes"])


class UploadOut(BaseModel):
    file_name: str
    file_size: int
    uploaded_at: datetime


class EditionOut(BaseModel):
    variant: str
    title: str
    page_url: str
    upload: UploadOut | None = None


class CodeOut(BaseModel):
    key: str
    title_uz: str
    title_ru: str
    editions: list[EditionOut]


def _code(key: str, variant: str) -> lc.LegalCode:
    code = lc.code_by_key(key)
    if code is None:
        raise HTTPException(status_code=404, detail="Bunday kodeks yo'q")
    if variant not in lc.VARIANTS:
        raise HTTPException(status_code=404, detail="Bunday nashr yo'q")
    return code


def _upload_out(row: Any) -> UploadOut:
    return UploadOut(file_name=row.file_name, file_size=row.file_size, uploaded_at=row.uploaded_at)


@router.get("", response_model=list[CodeOut])
async def list_codes(db: AsyncSession = Depends(get_db_session)) -> Any:  # noqa: B008
    uploads = {(row.code_key, row.variant): row for row in await lc.CodeUploads.all(db)}
    return [
        CodeOut(
            key=code.key,
            title_uz=code.title_uz,
            title_ru=code.title_ru,
            editions=[
                EditionOut(
                    variant=variant,
                    title=code.file_title(variant),
                    page_url=code.page_url(variant),
                    upload=(
                        _upload_out(uploads[(code.key, variant)])
                        if (code.key, variant) in uploads
                        else None
                    ),
                )
                for variant in lc.VARIANTS
            ],
        )
        for code in lc.CODES
    ]


def _file_name(file: UploadFile) -> str:
    name = (file.filename or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1].strip()
    if not name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Faqat .pdf fayl yuklanadi")
    return name[-255:]


@router.post("/{key}/{variant}/pdf", response_model=UploadOut)
async def upload_pdf(
    key: str,
    variant: str,
    file: UploadFile,
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> Any:
    _code(key, variant)
    name = _file_name(file)
    data = await file.read(lc.MAX_UPLOAD_BYTES + 1)
    if len(data) > lc.MAX_UPLOAD_BYTES:
        limit = lc.MAX_UPLOAD_BYTES // (1024 * 1024)
        raise HTTPException(
            status_code=413,
            detail=f"Fayl {limit} MB dan katta: Telegram bot bunday faylni yubora olmaydi",
        )
    try:
        await asyncio.to_thread(lc.check_pdf, data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    row = await lc.CodeUploads.save(db, key, variant, name, data)
    return _upload_out(row)


@router.delete("/{key}/{variant}/pdf")
async def delete_pdf(
    key: str,
    variant: str,
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, bool]:
    _code(key, variant)
    if not await lc.CodeUploads.delete(db, key, variant):
        raise HTTPException(status_code=404, detail="Bu nashrga PDF yuklanmagan")
    return {"ok": True}
