"""Shared test setup."""

from collections.abc import Iterator

import pytest

from app.api.v1.auth import reset_login_limiter
from app.api.v1.webapp import reset_webapp_limiters


@pytest.fixture(autouse=True)
def _fresh_login_limiter() -> Iterator[None]:
    """Each test starts with no failed CRM logins on record."""
    reset_login_limiter()
    reset_webapp_limiters()
    yield
    reset_login_limiter()
    reset_webapp_limiters()
