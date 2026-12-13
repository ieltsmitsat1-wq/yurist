"""Free document templates: storage order, bot views and the admin payload cleanup."""

import io
from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1.doc_templates import DocTemplateIn, _clean
from app.bot.handlers.public.templates import category_view, home_view, template_kb
from app.db.base import Base
from app.db.models.doc_template import DocTemplate
from app.services.doc_template_service import DocTemplateService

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


def test_admin_payload_blank_russian_fields_become_null() -> None:
    data = DocTemplateIn(category_uz="Oila", category_ru="  ", title_uz="Aliment", title_ru="", body_uz="Matn")
    values = _clean(data)
    assert values["category_ru"] is None
    assert values["title_ru"] is None
    assert values["body_ru"] is None
