"""Tests for the full CRM API (board, lead card, notes, tasks, analytics, export)."""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.main import app as fastapi_app
from app.db.base import Base
from app.db.models.system_access import SystemAccess
from app.db.models.transaction import Transaction
from app.db.models.user import User
from app.db.session import get_db_session

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


async def _override_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session


TABLES = [
    t for name, t in Base.metadata.tables.items() if name != "legal_chunks"
]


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


async def _seed_lawyer() -> int:
    async with SessionLocal() as s:
        lawyer = SystemAccess(telegram_id=5551, role="lawyer", name="Aziz Yurist")
        s.add(lawyer)
        await s.commit()
        return lawyer.id


@pytest.mark.asyncio
async def test_manual_lead_card_and_profile(client: AsyncClient) -> None:
    lawyer_id = await _seed_lawyer()
    res = await client.post(
        "/api/v1/crm/leads",
        json={
            "full_name": "Ali Valiyev",
            "phone_number": "+998901112233",
            "tags": "Oilaviy, VIP, vip",
            "deal_value": "1500000",
            "assigned_to_id": lawyer_id,
            "note": "Telefon orqali murojaat",
        },
    )
    assert res.status_code == 201
    lead_id = res.json()["id"]

    card = (await client.get(f"/api/v1/crm/leads/{lead_id}/card")).json()
    assert card["platform"] == "manual"
    assert card["profile"]["tags"] == ["oilaviy", "vip"]
    assert card["profile"]["deal_value"] == 1500000.0
    assert card["profile"]["assigned_to_name"] == "Aziz Yurist"
    assert len(card["notes"]) == 2

    upd = await client.put(
        f"/api/v1/crm/leads/{lead_id}/crm-profile",
        json={"email": "ali@example.com", "priority": "high", "clear_fields": ["deal_value"]},
    )
    assert upd.status_code == 200
    assert upd.json()["profile"]["email"] == "ali@example.com"
    assert upd.json()["profile"]["priority"] == "high"
    assert upd.json()["profile"]["deal_value"] is None

    bad = await client.put(f"/api/v1/crm/leads/{lead_id}/crm-profile", json={"assigned_to_id": 9999})
    assert bad.status_code == 400

    # Legacy endpoint still works for manual leads
    legacy = await client.get(f"/api/v1/crm/leads/{lead_id}")
    assert legacy.status_code == 200


@pytest.mark.asyncio
async def test_stage_moves_log_timeline_and_board_filters(client: AsyncClient) -> None:
    async with SessionLocal() as s:
        u1 = User(telegram_id=101, full_name="Bobur", phone_number="+998900000001")
        u2 = User(telegram_id=102, full_name="Dilnoza", platform="instagram")
        s.add_all([u1, u2])
        await s.commit()
        id1, id2 = u1.id, u2.id

    res = await client.put(f"/api/v1/crm/leads/{id1}/stage", json={"lead_status": "proposal_sent"})
    assert res.json()["changed"] is True
    notes = (await client.get(f"/api/v1/crm/leads/{id1}/notes")).json()
    assert notes[0]["note_type"] == "stage_change"

    bulk = await client.post(
        "/api/v1/crm/leads/bulk-stage", json={"user_ids": [id1, id2], "lead_status": "closed_won"}
    )
    assert bulk.json()["updated"] == 2

    board = (await client.get("/api/v1/crm/board", params={"search": "bob"})).json()
    assert [b["id"] for b in board] == [id1]
    ig = (await client.get("/api/v1/crm/board", params={"platform": "instagram"})).json()
    assert [b["id"] for b in ig] == [id2]


@pytest.mark.asyncio
async def test_notes_crud(client: AsyncClient) -> None:
    async with SessionLocal() as s:
        u = User(telegram_id=201, full_name="Nodir")
        s.add(u)
        await s.commit()
        uid = u.id

    created = await client.post(f"/api/v1/crm/leads/{uid}/notes", json={"text": "Qo'ng'iroq qilindi", "note_type": "call"})
    assert created.status_code == 201
    note_id = created.json()["id"]
    assert (await client.delete(f"/api/v1/crm/notes/{note_id}")).status_code == 200
    assert (await client.get(f"/api/v1/crm/leads/{uid}/notes")).json() == []
    assert (await client.post("/api/v1/crm/leads/99999/notes", json={"text": "x"})).status_code == 404


@pytest.mark.asyncio
async def test_tasks_lifecycle_and_due_filters(client: AsyncClient) -> None:
    async with SessionLocal() as s:
        u = User(telegram_id=301, full_name="Sardor")
        s.add(u)
        await s.commit()
        uid = u.id

    past = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    future = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    t1 = (await client.post("/api/v1/crm/tasks", json={"title": "Qayta qo'ng'iroq", "user_id": uid, "due_at": past})).json()
    await client.post("/api/v1/crm/tasks", json={"title": "Shartnoma", "due_at": future})

    assert t1["is_overdue"] is True
    assert t1["lead_name"] == "Sardor"
    overdue = (await client.get("/api/v1/crm/tasks", params={"due": "overdue"})).json()
    assert [t["id"] for t in overdue] == [t1["id"]]
    upcoming = (await client.get("/api/v1/crm/tasks", params={"due": "upcoming"})).json()
    assert len(upcoming) == 1

    done = (await client.put(f"/api/v1/crm/tasks/{t1['id']}", json={"status": "done"})).json()
    assert done["status"] == "done" and done["completed_at"] is not None
    assert (await client.get("/api/v1/crm/tasks", params={"due": "overdue"})).json() == []

    assert (await client.delete(f"/api/v1/crm/tasks/{t1['id']}")).status_code == 200
    assert (await client.put("/api/v1/crm/tasks/99999", json={"status": "done"})).status_code == 404


@pytest.mark.asyncio
async def test_board_insights_and_today(client: AsyncClient) -> None:
    old = datetime.now(UTC) - timedelta(days=10)
    async with SessionLocal() as s:
        fresh = User(telegram_id=501, full_name="Fresh", phone_number="+998900000501")
        stale = User(telegram_id=502, full_name="Stale", lead_status="proposal_sent", created_at=old)
        won = User(telegram_id=503, full_name="Won", lead_status="closed_won", created_at=old)
        s.add_all([fresh, stale, won])
        await s.commit()
        fresh_id, stale_id, won_id = fresh.id, stale.id, won.id

    past = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    await client.post("/api/v1/crm/tasks", json={"title": "Overdue call", "user_id": fresh_id, "due_at": past})
    await client.put(f"/api/v1/crm/leads/{fresh_id}/crm-profile", json={"priority": "high"})

    board = {b["id"]: b for b in (await client.get("/api/v1/crm/board")).json()}
    assert board[stale_id]["days_idle"] >= 9
    assert board[stale_id]["health"] == "danger"
    assert board[stale_id]["needs_next_step"] is True
    assert board[fresh_id]["health"] == "ok"
    assert board[fresh_id]["next_task"]["title"] == "Overdue call"
    assert board[fresh_id]["next_task"]["is_overdue"] is True
    assert board[fresh_id]["temperature"] == "hot"
    assert board[won_id]["temperature"] is None and board[won_id]["health"] == "ok"

    today = (await client.get("/api/v1/crm/today")).json()
    assert today["counts"]["overdue_tasks"] == 1
    assert [x["id"] for x in today["new_leads"]] == [fresh_id]
    assert [x["id"] for x in today["forgotten"]] == [stale_id]
    assert all(x["id"] != won_id for bucket in ("forgotten", "no_next_step") for x in today[bucket])


@pytest.mark.asyncio
async def test_analytics_and_csv_export(client: AsyncClient) -> None:
    async with SessionLocal() as s:
        won = User(telegram_id=401, full_name="=HYPERLINK()", lead_status="closed_won", phone_number="+998901234567")
        lost = User(telegram_id=402, full_name="Lost", lead_status="closed_lost")
        new = User(telegram_id=403, full_name="New")
        s.add_all([won, lost, new])
        await s.flush()
        s.add(Transaction(user_id=won.id, amount=Decimal(200000), payment_method="p2p_card", payment_status="completed"))
        s.add(Transaction(user_id=lost.id, amount=Decimal(50000), payment_method="p2p_card", payment_status="fulfilled"))
        s.add(Transaction(user_id=new.id, amount=Decimal(70000), payment_method="p2p_card", payment_status="refunded"))
        await s.commit()

    data = (await client.get("/api/v1/crm/analytics")).json()
    assert data["total_leads"] == 3
    assert data["won"] == 1 and data["lost"] == 1
    assert data["win_rate"] == 50.0
    assert data["total_revenue"] == 250000.0  # a fulfilled service is still paid, a refund is not
    assert data["paying_clients"] == 2
    assert any(f["stage"] == "closed_won" and f["count"] == 1 for f in data["funnel"])

    csv_res = await client.get("/api/v1/crm/export.csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    body = csv_res.text
    assert "'=HYPERLINK()" in body
    assert "+998901234567" in body and "'+998901234567" not in body


@pytest.mark.asyncio
async def test_review_fixes_stage_validation_notes_tags(client: AsyncClient) -> None:
    res = await client.post("/api/v1/crm/leads", json={"full_name": "X", "lead_status": "closed_wonn"})
    assert res.status_code == 422

    res = await client.post("/api/v1/crm/leads", json={"full_name": "Tagged", "tags": "ishsiz"})
    lead_id = res.json()["id"]
    res = await client.put(f"/api/v1/crm/leads/{lead_id}/stage", json={"lead_status": "bogus"})
    assert res.status_code == 422

    # whole-tag match only, and LIKE wildcards are literal
    assert (await client.get("/api/v1/crm/board", params={"tag": "ish"})).json() == []
    assert len((await client.get("/api/v1/crm/board", params={"tag": "ishsiz"})).json()) == 1
    assert (await client.get("/api/v1/crm/board", params={"search": "_"})).json() == []

    # automatic notes are protected, ordinary ones can be deleted
    notes = (await client.get(f"/api/v1/crm/leads/{lead_id}/notes")).json()
    system_note = next(n for n in notes if n["note_type"] == "system")
    assert (await client.delete(f"/api/v1/crm/notes/{system_note['id']}")).status_code == 400
    own = (await client.post(f"/api/v1/crm/leads/{lead_id}/notes", json={"text": "hi"})).json()
    assert (await client.delete(f"/api/v1/crm/notes/{own['id']}")).status_code == 200

    # timestamps always carry an offset
    assert notes[0]["created_at"].endswith("+00:00")


def test_local_day_window_uses_tashkent_time() -> None:
    from app.services.crm_insights import local_day_window

    # 20:00 UTC on Dec 5 is already 01:00 on Dec 6 in Tashkent
    start, end = local_day_window(datetime(2026, 12, 5, 20, 0, tzinfo=UTC))
    assert start == datetime(2026, 12, 5, 19, 0, tzinfo=UTC)
    assert end == datetime(2026, 12, 6, 19, 0, tzinfo=UTC)
