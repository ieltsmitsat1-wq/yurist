"""Free document templates: storage order, bot views and the admin payload cleanup."""

import io
from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.doc_templates import DocTemplateIn, _clean
from app.bot.handlers.public.templates import category_view, home_view, template_kb
from app.db.base import Base
from app.db.models.doc_template import DocTemplate
from app.services.doc_template_service import DocTemplateService, guess_category

engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [Base.metadata.tables[DocTemplate.__tablename__]]


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


def _tpl(id_: int, category: str, title: str, order: int = 0, **kw: object) -> DocTemplate:
    return DocTemplate(id=id_, category_uz=category, title_uz=title, body_uz="Matn", order=order, **kw)


async def test_list_active_skips_inactive_and_keeps_order(session: AsyncSession) -> None:
    session.add_all(
        [
            _tpl(1, "Mehnat", "B", order=2),
            _tpl(2, "Oila", "A", order=1),
            _tpl(3, "Mehnat", "Yashirin", order=0, is_active=False),
        ]
    )
    await session.commit()

    templates = await DocTemplateService.list_active(session)

    assert [t.id for t in templates] == [2, 1]
    assert DocTemplateService.categories(templates) == ["Oila", "Mehnat"]


def test_views_navigate_categories_and_offer_paid_drafting() -> None:
    templates = [
        _tpl(1, "Mehnat", "Ish haqi", category_ru="Трудовое"),
        _tpl(2, "Oila", "Aliment"),
        _tpl(3, "Mehnat", "Ishga tiklash"),
    ]

    _, home = home_view(templates, "ru")
    assert [(r[0].text, r[0].callback_data) for r in home.inline_keyboard] == [
        ("Трудовое", "tpl:c:0"),
        ("Oila", "tpl:c:1"),  # no Russian name: falls back to Uzbek
    ]

    view = category_view(templates, 0, "uz")
    assert view is not None
    assert [r[0].callback_data for r in view[1].inline_keyboard] == ["tpl:t:1", "tpl:t:3", "tpl:home"]
    assert category_view(templates, 5, "uz") is None

    kb = template_kb(templates, templates[2], "uz")
    assert [r[0].callback_data for r in kb.inline_keyboard] == ["order_service:claim", "tpl:c:0"]


def test_extract_endpoint_reads_docx_and_rejects_unknown_format() -> None:
    from docx import Document
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.v1.doc_templates import router

    doc = Document()
    doc.add_paragraph("Ariza")
    doc.add_paragraph("[F.I.Sh.]")
    buf = io.BytesIO()
    doc.save(buf)

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    ok = client.post("/doc-templates/extract", files={"file": ("ariza.docx", buf.getvalue())})
    assert ok.status_code == 200
    assert ok.json() == {"text": "Ariza\n\n[F.I.Sh.]"}

    bad = client.post("/doc-templates/extract", files={"file": ("rasm.png", b"x")})
    assert bad.status_code == 400


def test_guess_category_from_title() -> None:
    assert guess_category("Aliment qat'iy summada undirilishi to'g'risida ariza") == "Oila huquqi"
    assert guess_category("Ishga tiklash to'g'risida ariza") == "Mehnat huquqi"
    assert guess_category("Farzandlikka olish to'g'risida ariza") == "Oila huquqi"  # "olish" is not "ish"
    assert guess_category("Vasiyatnomani haqiqiy emas deb topish arizasi") == "Meros"
    assert guess_category("Vindikatsiya") == "Fuqarolik huquqi"
    assert guess_category("Alimentlar undirish to'g'risida sud buyrug'ini chiqarish haqida ariza") == "Oila huquqi"


async def test_bulk_upload_stores_originals_and_bot_reads_them(session: AsyncSession) -> None:
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from app.api.v1.doc_templates import router
    from app.db.session import get_db_session

    docx = _docx_bytes("Ariza", "[F.I.Sh.]")
    app = FastAPI()
    app.include_router(router)

    async def _db() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_db_session] = _db
    client = AsyncClient(transport=ASGITransport(app=app), base_url="http://t")

    res = await client.post(
        "/doc-templates/bulk",
        files=[
            ("files", ("namunaIshga tiklash.docx", docx)),  # renamed copy, listed first
            ("files", ("Ishga tiklash.docx", docx)),
            ("files", ("Aliment.docx", _docx_bytes("Boshqa"))),
            ("files", ("Buzuq.docx", b"not a zip")),
            ("files", ("~$iment.docx", b"lock")),
        ],
    )
    assert res.status_code == 200
    body = res.json()
    assert body["created"] == ["Ishga tiklash", "Aliment"]
    assert body["skipped"] == ["namunaIshga tiklash.docx"]
    assert [f.split(":")[0] for f in body["failed"]] == ["Buzuq.docx"]

    templates = await DocTemplateService.list_active(session)
    by_title = {t.title_uz: t for t in templates}
    assert by_title["Ishga tiklash"].category_uz == "Mehnat huquqi"
    assert by_title["Ishga tiklash"].file_name == "Ishga tiklash.docx"
    assert await DocTemplateService.file_data(session, by_title["Ishga tiklash"].id) == docx

    again = await client.post("/doc-templates/bulk", files=[("files", ("Aliment.docx", docx))])
    assert again.json() == {"created": [], "skipped": ["Aliment.docx"], "failed": []}

    tid = by_title["Aliment"].id
    assert (await client.delete(f"/doc-templates/{tid}/file")).json()["file_name"] is None
    assert await DocTemplateService.file_data(session, tid) is None
    bad = await client.post(f"/doc-templates/{tid}/file", files={"file": ("ariza.txt", b"x")})
    assert bad.status_code == 400


def _docx_bytes(*paragraphs: str) -> bytes:
    from docx import Document

    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_admin_payload_blank_russian_fields_become_null() -> None:
    data = DocTemplateIn(category_uz="Oila", category_ru="  ", title_uz="Aliment", title_ru="", body_uz="Matn")
    values = _clean(data)
    assert values["category_ru"] is None
    assert values["title_ru"] is None
    assert values["body_ru"] is None
