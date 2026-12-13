"""Client for TolovAPI, the API behind the @AvtoTolovApp Telegram bot.

TolovAPI watches the shop's HUMO/UZCARD card and marks a payment as paid when a transfer of the
exact amount arrives. Flow: ``payment/create`` gives a card number and an exact amount, the client
transfers it, and ``payment/status`` turns ``paid`` (or ``cancel`` after five minutes with no money).

The shop id and key come from Railway variables and never leave the server.
"""

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

STATUS_PENDING = "pending"
STATUS_PAID = "paid"
STATUS_CANCEL = "cancel"

# TolovAPI cancels a payment that gets no money within five minutes
DEFAULT_LIFETIME_SECONDS = 5 * 60
_TIMEOUT = httpx.Timeout(10.0)
_TASHKENT = timezone(timedelta(hours=5))
# How many times a busy amount is swapped for the one TolovAPI suggests
_MAX_AMOUNT_RETRIES = 3


class TolovApiError(Exception):
    """TolovAPI refused the call or could not be reached."""


@dataclass(frozen=True)
class TolovPayment:
    payment_id: str
    amount: int
    card_number: str
    expires_at: float  # unix time


@dataclass(frozen=True)
class TolovStatus:
    status: str
    amount: int | None
    order_id: str | None
    test: bool


def is_configured() -> bool:
    return settings.tolovapi_enabled


def _headers() -> dict[str, str]:
    return {"X-Shop-Key": settings.TOLOVAPI_SHOP_KEY.strip(), "Accept": "application/json"}


def _shop_id() -> int | str:
    raw = settings.TOLOVAPI_SHOP_ID.strip()
    return int(raw) if raw.isdigit() else raw


def _url(path: str) -> str:
    return settings.TOLOVAPI_BASE_URL.rstrip("/") + "/" + path


def _parse_expiry(value: Any, now: float) -> float:
    """expires_at as unix time. TolovAPI does not document its format, so the usual ones are read,
    and anything that does not land within the next quarter hour falls back to five minutes."""
    moment: float | None = None
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value.strip())
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        moment = float(value) / 1000 if value > 10**12 else float(value)
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip())
        except ValueError:
            parsed = None
        if parsed is not None:
            # a time without an offset is read as Tashkent time, where TolovAPI works
            moment = (parsed if parsed.tzinfo else parsed.replace(tzinfo=_TASHKENT)).timestamp()
    if moment is None or not now < moment <= now + 15 * 60:
        return now + DEFAULT_LIFETIME_SECONDS
    return moment


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _as_int(value: Any) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


async def create_payment(
    amount: int, order_id: str, *, client: httpx.AsyncClient | None = None
) -> TolovPayment:
    """Open a payment for ``amount`` so'm. A busy amount is replaced by TolovAPI's suggestion."""
    async with _client(client) as http:
        for _ in range(_MAX_AMOUNT_RETRIES + 1):
            body = {"shop_id": _shop_id(), "amount": amount, "order_id": order_id}
            response = await _call(http.post(_url("payment/create"), json=body, headers=_headers()))
            data = _json(response)
            if response.status_code == 409 and data.get("error_code") == "amount_busy":
                suggested = _as_int(data.get("suggested_amount"))
                if suggested is None or suggested <= 0:
                    break
                amount = suggested
                continue
            if response.is_success and data.get("payment_id") and data.get("card_number"):
                return TolovPayment(
                    payment_id=str(data["payment_id"]),
                    amount=_as_int(data.get("amount")) or amount,
                    card_number=str(data["card_number"]),
                    expires_at=_parse_expiry(data.get("expires_at"), time.time()),
                )
            logger.warning("TolovAPI create refused (HTTP %d): %s", response.status_code, data.get("error_code"))
            raise TolovApiError(f"create failed: HTTP {response.status_code}")
    raise TolovApiError("amount busy")


async def payment_status(payment_id: str, *, client: httpx.AsyncClient | None = None) -> TolovStatus:
    async with _client(client) as http:
        params = {"shop_id": str(_shop_id()), "payment_id": payment_id}
        response = await _call(http.get(_url("payment/status"), params=params, headers=_headers()))
    data = _json(response)
    status = str(data.get("status") or "")
    if not response.is_success or status not in (STATUS_PENDING, STATUS_PAID, STATUS_CANCEL):
        raise TolovApiError(f"status failed: HTTP {response.status_code}")
    order_id = data.get("order_id")
    return TolovStatus(
        status=status,
        amount=_as_int(data.get("amount")),
        order_id=str(order_id) if order_id is not None else None,
        test=bool(data.get("test")),
    )


async def cancel_payment(payment_id: str, *, client: httpx.AsyncClient | None = None) -> None:
    async with _client(client) as http:
        body = {"shop_id": _shop_id(), "payment_id": payment_id}
        response = await _call(http.post(_url("payment/cancel"), json=body, headers=_headers()))
    if not response.is_success:
        raise TolovApiError(f"cancel failed: HTTP {response.status_code}")


class _client:
    """Use the given httpx client, or open (and close) a short-lived one."""

    def __init__(self, client: httpx.AsyncClient | None) -> None:
        self._given = client
        self._own: httpx.AsyncClient | None = None

    async def __aenter__(self) -> httpx.AsyncClient:
        if self._given is not None:
            return self._given
        self._own = httpx.AsyncClient(timeout=_TIMEOUT)
        return self._own

    async def __aexit__(self, *exc: object) -> None:
        if self._own is not None:
            await self._own.aclose()


async def _call(request: Any) -> httpx.Response:
    try:
        response: httpx.Response = await request
    except httpx.HTTPError as e:
        raise TolovApiError(f"unreachable: {type(e).__name__}") from None
    return response
