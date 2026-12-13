"""Admin CRUD for the free document templates («📄 Ariza namunalari»)."""

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.doc_template import DocTemplate
from app.db.session import get_db_session
from app.services.ai.document import DocumentParser

router = APIRouter(prefix="/doc-templates", tags=["doc-templates"])


class DocTemplateIn(BaseModel):
    category_uz: str = Field(min_length=1, max_length=100)
    category_ru: str | None = Field(default=None, max_length=100)
    title_uz: str = Field(min_length=1, max_length=255)
    title_ru: str | None = Field(default=None, max_length=255)
    body_uz: str = Field(min_length=1)
    body_ru: str | None = None
    order: int = 0
    is_active: bool = True


class DocTemplateOut(DocTemplateIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


def _clean(data: DocTemplateIn) -> dict[str, Any]:
    """Blank optional Russian fields become NULL so the bot falls back to Uzbek."""
    values = data.model_dump()
    for key in ("category_ru", "title_ru", "body_ru"):
        if not (values[key] or "").strip():
            values[key] = None
    return values


@router.get("", response_model=list[DocTemplateOut])
async def list_templates(db: AsyncSession = Depends(get_db_session)) -> Any:  # noqa: B008
    stmt = select(DocTemplate).order_by(DocTemplate.order.asc(), DocTemplate.id.asc())
    return (await db.execute(stmt)).scalars().all()


MAX_UPLOAD_BYTES = 5 * 1024 * 1024


@router.post("/extract")
async def extract_template_text(file: UploadFile) -> dict[str, str]:
    """Turn an uploaded .docx/.pdf/.txt sample into body text for the template form."""
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Fayl 5 MB dan katta")
    try:
        text = await asyncio.to_thread(DocumentParser.extract_text, file.filename or "", data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if not text.strip():
        raise HTTPException(status_code=400, detail="Fayldan matn topilmadi")
    return {"text": text.strip()}


@router.post("", response_model=DocTemplateOut)
async def create_template(
    data: DocTemplateIn, db: AsyncSession = Depends(get_db_session)  # noqa: B008
) -> Any:
    template = DocTemplate(**_clean(data))
    db.add(template)
    await db.commit()
    await db.refresh(template)
    return template


@router.put("/{template_id}", response_model=DocTemplateOut)
async def update_template(
    template_id: int, data: DocTemplateIn, db: AsyncSession = Depends(get_db_session)  # noqa: B008
) -> Any:
    template = await db.get(DocTemplate, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    for field, value in _clean(data).items():
        setattr(template, field, value)
    await db.commit()
    await db.refresh(template)
    return template


@router.delete("/{template_id}")
async def delete_template(template_id: int, db: AsyncSession = Depends(get_db_session)) -> Any:  # noqa: B008
    template = await db.get(DocTemplate, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    await db.delete(template)
    await db.commit()
    return {"ok": True}
