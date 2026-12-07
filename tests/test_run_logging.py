"""Startup logging never prints the database password."""

from run import masked_database_url


def test_masks_password() -> None:
    url = "postgresql+asyncpg://postgres:s3cretPass@postgres.railway.internal:5432/railway"
    masked = masked_database_url(url)
    assert "s3cretPass" not in masked
    assert masked == "postgresql+asyncpg://postgres:***@postgres.railway.internal:5432/railway"


def test_sqlite_url_unchanged() -> None:
    assert masked_database_url("sqlite+aiosqlite:///./yurist.db") == "sqlite+aiosqlite:///./yurist.db"


def test_unparseable_url_hidden() -> None:
    assert masked_database_url("not a url :: secret") == "<unparseable DATABASE_URL>"
