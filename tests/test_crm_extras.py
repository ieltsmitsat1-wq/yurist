"""Tests for matters (cases/deadlines), quick replies and the extra "Today" buckets."""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.main import app as fastapi_app
from app.db.base import Base
from app.db.models.chat_message import ChatMessage
from app.db.models.user import User
from app.db.session import get_db_session

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]


async def _override_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    previous = fastapi_app.dependency_overrides.get(get_db_session)
    fastapi_app.dependency_overrides[get_db_session] = _override_db
    async with AsyncClient(transport=ASGITransport(app=fastapi_app), base_url="http://test") as c:
        yield c
    if previous is not None:
        fastapi_app.dependency_overrides[get_db_session] = previous
    else:
        fastapi_app.dependency_overrides.pop(get_db_session, None)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


async def _seed_lead(with_unanswered_message: bool = False) -> int:
    async with SessionLocal() as s:
        user = User(telegram_id=880011, full_name="Dilnoza", lead_status="new")
        s.add(user)
        await s.flush()
        if with_unanswered_message:
            s.add(ChatMessage(user_id=user.id, telegram_id=880011, sender_type="user", text="Javob bering"))
        await s.commit()
        return user.id


@pytest.mark.asyncio
async def test_matter_crud_and_today_deadlines(client: AsyncClient) -> None:
    user_id = await _seed_lead()
    soon = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    res = await client.post(
        "/api/v1/crm/matters",
        json={"user_id": user_id, "title": "Aliment undirish", "court": "Yunusobod sudi", "next_date": soon},
    )
    assert res.status_code == 201, res.text
    matter = res.json()
    assert matter["lead_name"] == "Dilnoza" and matter["is_soon"] is True

    today = (await client.get("/api/v1/crm/today")).json()
    assert [m["id"] for m in today["deadlines"]] == [matter["id"]]

    closed = {**matter, "status": "closed"}
    res = await client.put(f"/api/v1/crm/matters/{matter['id']}", json=closed)
    assert res.json()["status"] == "closed"
    assert (await client.get("/api/v1/crm/matters?status=open")).json() == []

    assert (await client.post("/api/v1/crm/matters", json={"user_id": 999999, "title": "X"})).status_code == 404
    assert (await client.delete(f"/api/v1/crm/matters/{matter['id']}")).json() == {"ok": True}


@pytest.mark.asyncio
async def test_today_lists_unanswered_chat(client: AsyncClient) -> None:
    user_id = await _seed_lead(with_unanswered_message=True)
    today = (await client.get("/api/v1/crm/today")).json()
    assert [c["id"] for c in today["unanswered"]] == [user_id]
    assert today["counts"]["unanswered"] == 1


@pytest.mark.asyncio
async def test_quick_replies_seed_and_crud(client: AsyncClient) -> None:
    seeded = (await client.get("/api/v1/quick-replies")).json()
    assert len(seeded) >= 3

    created = (await client.post("/api/v1/quick-replies", json={"title": "Narxlar", "text": "Konsultatsiya 100 000"})).json()
    titles = [r["title"] for r in (await client.get("/api/v1/quick-replies")).json()]
    assert "Narxlar" in titles

    assert (await client.delete(f"/api/v1/quick-replies/{created['id']}")).json() == {"ok": True}
    assert (await client.delete(f"/api/v1/quick-replies/{created['id']}")).status_code == 404


async def test_inbox_profile_sets_free_questions(client: AsyncClient) -> None:
    """The inbox card can top up a client's free questions; negative values are refused."""
    lead_id = await _seed_lead()
    res = await client.put(f"/api/v1/crm/leads/{lead_id}/profile", json={"free_questions_left": 5})
    assert res.status_code == 200 and res.json()["free_questions_left"] == 5

    bad = await client.put(f"/api/v1/crm/leads/{lead_id}/profile", json={"free_questions_left": -1})
    assert bad.status_code == 422

    dialogs = (await client.get("/api/v1/chats")).json()
    assert any(d["user_id"] == lead_id and d["free_questions_left"] == 5 for d in dialogs)
