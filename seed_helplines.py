"""Fill the helplines table by hand (the bot also does this on start).

Seeds the checked catalog from app/services/helpline_catalog.py into an empty table,
and replaces an untouched catalog from earlier versions. Admin rows are left alone.
"""

import asyncio

from app.db.base import Base
from app.db.session import AsyncSessionLocal, engine
from app.services.helpline_service import HelplineService


async def seed_helplines() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal() as session:
        await HelplineService.seed_default_helplines(session)
        added = await HelplineService.refresh_unedited_defaults(session)
        print(f"Helplines ready (refreshed: {added} added).")


if __name__ == "__main__":
    asyncio.run(seed_helplines())
