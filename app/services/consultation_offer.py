"""Resolve which catalog service a CTA button (order_service:<type>) should open.

Phone and office consultations are not separate service_type values in the catalog,
so they are matched by title among active services, falling back to the generic
"consultation" service.
"""

from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.service import Service
from app.services.org_settings_service import OrgSettingsService
from app.services.payment_service import PaymentService
from app.services.services_sheet import sync_catalog

_PHONE_MARKERS = ("telefon", "телефон", "phone", "qo'ng'iroq", "звон")


def _title(service: Service) -> str:
    return f"{service.title_uz or ''} {service.title_ru or ''}"


def is_office_service(service: Service) -> bool:
    """True if the service is the in-person office consultation."""
    return OrgSettingsService.is_office_service_ref(_title(service))


def is_phone_service(service: Service) -> bool:
    """True if the service is a phone consultation."""
    title = _title(service).lower()
    return not is_office_service(service) and any(m in title for m in _PHONE_MARKERS)


def pick_request_service(services: Sequence[Service], region: str, office: bool = False) -> Service | None:
    """Paid service for "Huquqshunosga murojaat": a sheet row named "...murojaat...", else the phone
    (or, with ``office``, the office) consultation. Office rows are kept apart from phone rows.
    A row for the client's region wins over a row without a region."""
    murojaat = [s for s in services if "murojaat" in _title(s).lower()]
    if office:
        candidates = [s for s in murojaat if is_office_service(s)]
        candidates = candidates or [s for s in services if is_office_service(s)]
    else:
        candidates = [s for s in murojaat if not is_office_service(s)]
        candidates = candidates or [s for s in services if is_phone_service(s)]
    key = region.split()[0].lower() if region.strip() else ""
    regional = [s for s in candidates if key and key in s.title_uz.lower().rsplit(" — ", 1)[-1]]
    general = [s for s in candidates if " — " not in s.title_uz]
    best = regional or general or candidates
    return best[0] if best else None


def pick_consultation_service(services: list[Service], cta_type: str) -> Service | None:
    """Choose the phone or office consultation from active services (no DB access)."""
    if cta_type == "office_consultation":
        office = [s for s in services if is_office_service(s)]
        if office:
            return office[0]
    elif cta_type == "phone_consultation":
        phone = [s for s in services if is_phone_service(s)]
        if phone:
            return phone[0]

    generic = [s for s in services if s.service_type == "consultation"]
    if cta_type == "phone_consultation":
        # Never sell an office visit to someone who asked for a phone call; with no
        # suitable service the caller falls back to the lawyer's contact card.
        generic = [s for s in generic if not is_office_service(s)]
    return generic[0] if generic else None


async def resolve_cta_service(session: AsyncSession, cta_type: str) -> Service | None:
    """Return the active service that a CTA button of this type should open."""
    await sync_catalog(session)  # the services sheet, when set up, decides what is on sale
    if cta_type not in ("phone_consultation", "office_consultation"):
        service = await PaymentService.get_service_by_type(session, cta_type)
        if not service:
            await PaymentService.seed_default_services(session)
            service = await PaymentService.get_service_by_type(session, cta_type)
        return service

    services = list(await PaymentService.get_active_services(session))
    if not services:
        await PaymentService.seed_default_services(session)
        services = list(await PaymentService.get_active_services(session))
    return pick_consultation_service(services, cta_type)
