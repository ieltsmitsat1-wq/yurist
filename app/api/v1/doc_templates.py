"""Admin CRUD for the free document templates («📄 Ariza namunalari»)."""

import asyncio
import hashlib
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.doc_template import DocTemplate
from app.db.session import get_db_session
from app.services.ai.document import DocumentParser
from app.services.doc_template_service import guess_category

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
    file_name: str | None = None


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
STORED_EXTS = ("docx", "pdf")


async def _read_upload(file: UploadFile) -> tuple[bytes, str]:
    """(raw bytes, extracted text) of an uploaded sample; 4xx on a bad or empty file."""
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail=f"{file.filename}: fayl 5 MB dan katta")
    try:
        text = await asyncio.to_thread(DocumentParser.extract_text, file.filename or "", data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"{file.filename}: {e}") from e
    return data, text.strip()


def _stored_name(file: UploadFile) -> str:
    name = (file.filename or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if name.lower().rsplit(".", 1)[-1] not in STORED_EXTS:
        raise HTTPException(status_code=400, detail=f"{name}: faqat .docx yoki .pdf fayl biriktiriladi")
    return name[-255:]


@router.post("/extract")
async def extract_template_text(file: UploadFile) -> dict[str, str]:
    """Turn an uploaded .docx/.pdf/.txt sample into body text for the template form."""
    _, text = await _read_upload(file)
    if not text:
        raise HTTPException(status_code=400, detail="Fayldan matn topilmadi")
    return {"text": text}


@router.post("/bulk")
async def bulk_upload_templates(
    files: list[UploadFile],
    category: str | None = Form(default=None, max_length=100),
    db: AsyncSession = Depends(get_db_session),  # noqa: B008
) -> dict[str, Any]:
    """One template per file: title from the file name, the file itself is sent by the bot.

    Files whose title already exists, or whose bytes repeat an earlier file, are skipped.
    """
    existing = {t.lower() for t in (await db.execute(select(DocTemplate.title_uz))).scalars()}
    seen_hashes: set[str] = set()
    created: list[str] = []
    skipped: list[str] = []
    failed: list[str] = []
    # "namuna…" files are usually renamed copies: let the properly named original win the duplicate check
    for file in sorted(files, key=lambda f: (f.filename or "").lower().startswith("namuna")):
        if (file.filename or "").rsplit("/", 1)[-1].startswith("~$"):  # Word's lock file of an open document
            continue
        try:
            name = _stored_name(file)
            data, text = await _read_upload(file)
        except HTTPException as e:  # one broken file must not sink the whole batch
            failed.append(str(e.detail))
            continue
        title = name.rsplit(".", 1)[0].strip()
        title = title[len("namuna"):].strip() if title.lower().startswith("namuna") and len(title) > 6 else title
        digest = hashlib.sha256(data).hexdigest()
        if title.lower() in existing or digest in seen_hashes:
            skipped.append(name)
            continue
        existing.add(title.lower())
        seen_hashes.add(digest)
        db.add(
            DocTemplate(
                category_uz=(category or "").strip() or guess_category(title),
                title_uz=title[:255],
                body_uz=text or title,
                file_name=name,
                file_data=data,
            )
        )
        created.append(title)
    await db.commit()
    return {"created": created, "skipped": skipped, "failed": failed}


@router.post("/{template_id}/file", response_model=DocTemplateOut)
async def attach_template_file(
    template_id: int, file: UploadFile, db: AsyncSession = Depends(get_db_session)  # noqa: B008
) -> Any:
    """Attach (or replace) the original file the bot sends for this template."""
    template = await db.get(DocTemplate, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    template.file_name = _stored_name(file)
    template.file_data, _ = await _read_upload(file)
    await db.commit()
    await db.refresh(template)
    return template


@router.delete("/{template_id}/file", response_model=DocTemplateOut)
async def remove_template_file(template_id: int, db: AsyncSession = Depends(get_db_session)) -> Any:  # noqa: B008
    """Drop the original file: the bot goes back to building a DOCX from the text."""
    template = await db.get(DocTemplate, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    template.file_name = None
    template.file_data = None
    await db.commit()
    await db.refresh(template)
    return template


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
