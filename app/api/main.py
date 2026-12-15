"""FastAPI main application with lifespan, webhook, and background scheduler."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from aiogram.types import InlineKeyboardMarkup
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.auth import router as auth_router
from app.api.v1.case_status import page_router as case_status_page_router
from app.api.v1.case_status import router as case_status_router
from app.api.v1.chats import router as chats_router
from app.api.v1.crm import router as crm_router
from app.api.v1.crm_pro import router as crm_pro_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.doc_templates import router as doc_templates_router
from app.api.v1.health import router as health_router
from app.api.v1.helplines import router as helplines_router
from app.api.v1.instagram import router as instagram_router
from app.api.v1.law_updates import router as law_updates_router
from app.api.v1.lawyer_requests import router as lawyer_requests_router
from app.api.v1.legal_codes import router as legal_codes_router
from app.api.v1.mandatory_channels import router as channels_router
from app.api.v1.matters import router as matters_router
from app.api.v1.push_content import router as push_content_router
from app.api.v1.quick_replies import router as quick_replies_router
from app.api.v1.quiz import router as quiz_router
from app.api.v1.services import router as services_router
from app.api.v1.settings import router as settings_router
from app.api.v1.transactions import router as transactions_router
from app.api.v1.webapp import body_too_large
from app.api.v1.webapp import page_router as webapp_page_router
from app.api.v1.webapp import router as webapp_router
from app.api.v1.webhook import router as webhook_router
from app.bot.bot_instance import bot, dp
from app.bot.main import setup_bot_dispatcher
from app.core.config import settings
from app.core.redis import close_redis_client
from app.core.security import verify_admin_access
from app.db.session import AsyncSessionLocal
from app.services import deadline_service, law_updates, push_service
from app.services.scheduler_service import RetargetingSchedulerService

logger = logging.getLogger(__name__)

# Initialize background scheduler for lead nurturing
scheduler = AsyncIOScheduler()
retargeting_service = RetargetingSchedulerService()


async def _send_followups(hours: int) -> None:
    """Send follow-up messages to leads needing nurturing at the given hour mark."""
    async with AsyncSessionLocal() as session:
        leads = await retargeting_service.get_leads_needing_followup(session, hours=hours)
        for user, inquiry in leads:
            try:
                msg = await retargeting_service.generate_followup_message(
                    user, inquiry, hours=hours
                )
                await bot.send_message(chat_id=user.telegram_id, text=msg)
                logger.info("Sent %dh nurturing reminder to user %d", hours, user.id)
            except Exception as e:  # noqa: BLE001
                logger.warning("Failed to send %dh reminder to user %d: %s", hours, user.id, e)


async def run_retargeting_job() -> None:
    """Hourly background job checking for leads needing 24h/48h reminders."""
    logger.info("Running lead nurturing retargeting check...")
    try:
        await _send_followups(24)
        await _send_followups(48)
    except Exception as e:  # noqa: BLE001
        logger.error("Error running retargeting job: %s", e)


async def run_instagram_window_watcher_job() -> None:
    """Quarter-hourly background job monitoring 24h Instagram window expirations and warnings."""
    try:
        from app.core.redis import get_redis_client
        from app.services.instagram.window_watcher import InstagramWindowWatcherService

        redis_client = await get_redis_client()
        async with AsyncSessionLocal() as session:
            count = await InstagramWindowWatcherService.run_window_check(
                session=session,
                redis_client=redis_client,
            )
            if count > 0:
                logger.info("Instagram window watcher sent %d closing warnings", count)
    except Exception as e:  # noqa: BLE001
        logger.error("Error in instagram_window_watcher_job: %s", e)


async def _send_push(chat_id: int, text: str, markup: InlineKeyboardMarkup) -> object:
    return await bot.send_message(chat_id, text, reply_markup=markup, disable_web_page_preview=True)


async def _send_text(chat_id: int, text: str) -> object:
    return await bot.send_message(chat_id, text)


async def run_daily_push_job() -> None:
    """Daily quiz question or "Bilasizmi?" fact to every opted-in Telegram user."""
    try:
        async with AsyncSessionLocal() as session:
            await push_service.run_daily_push(session, _send_push)
    except Exception as e:  # noqa: BLE001
        logger.error("Error in daily_push_job: %s", e)


async def run_law_digest_job() -> None:
    """Weekly Lex.uz law-news digest; does nothing until switched on in the admin panel."""
    try:
        async with AsyncSessionLocal() as session:
            await law_updates.run_weekly_digest(session, _send_push)
    except Exception as e:  # noqa: BLE001
        logger.error("Error in law_digest_job: %s", e)


async def run_deadline_reminders_job() -> None:
    """Lawyer deadline reminders: 3 days before, 1 day before and on the day."""
    try:
        async with AsyncSessionLocal() as session:
            count = await deadline_service.send_due_reminders(session, _send_text)
            if count:
                logger.info("Sent %d deadline reminders", count)
    except Exception as e:  # noqa: BLE001
        logger.error("Error in deadline_reminders_job: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan managing startup and shutdown tasks."""
    logger.info("Starting up Yurist LegalTech AI Platform...")
    if settings.is_production:
        for problem in settings.production_config_problems():
            logger.error("Security setting needed: %s", problem)

    # 1. Setup bot dispatcher with all routers
    setup_bot_dispatcher(dp)

    # 2. Setup webhook if URL provided
    if settings.WEBHOOK_URL:
        try:
            await bot.set_webhook(
                url=settings.WEBHOOK_URL,
                secret_token=settings.WEBHOOK_SECRET,
                drop_pending_updates=True,
            )
            logger.info("Configured Telegram webhook at: %s", settings.WEBHOOK_URL)
        except Exception as e:  # noqa: BLE001
            logger.warning("Could not set webhook (proceeding in local mode): %s", e)

    # 3. Start background lead nurturing & Instagram window watcher schedulers
    scheduler.add_job(run_retargeting_job, "interval", minutes=60, id="retargeting_job")
    scheduler.add_job(run_instagram_window_watcher_job, "interval", minutes=15, id="ig_window_watcher_job")
    # F14 daily quiz / "Bilasizmi?" at 10:00 Tashkent (05:00 UTC); F6.4 lawyer deadline reminders
    scheduler.add_job(run_daily_push_job, "cron", hour=5, minute=0, timezone="UTC", id="daily_push_job")
    scheduler.add_job(run_deadline_reminders_job, "interval", minutes=5, id="deadline_reminders_job")
    # Weekly law-news digest: checks every 10 minutes whether this week's send time has come
    scheduler.add_job(
        run_law_digest_job, "interval", minutes=10, id="law_digest_job", max_instances=1, coalesce=True
    )
    scheduler.start()
    logger.info("Started background APScheduler")

    yield

    logger.info("Shutting down Yurist LegalTech AI Platform...")
    # Shutdown tasks
    if scheduler.running:
        scheduler.shutdown(wait=False)
    await bot.session.close()
    await close_redis_client()


def create_app() -> FastAPI:
    """Create and configure FastAPI application."""
    # The interactive API docs list every endpoint, so a deployed server hides them.
    hide_docs = settings.is_production
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None if hide_docs else "/docs",
        redoc_url=None if hide_docs else "/redoc",
        openapi_url=None if hide_docs else "/openapi.json",
    )

    # CORS for admin dashboard (CORS_ALLOW_ORIGINS, comma separated; "*" allows any origin)
    cors_origins = [o.strip() for o in settings.CORS_ALLOW_ORIGINS.split(",") if o.strip()] or ["*"]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def limit_webapp_body(request: Request, call_next):  # type: ignore[no-untyped-def]
        # Mini App uploads are refused by size before their body is read
        if request.method == "POST" and body_too_large(
            request.url.path, request.headers.get("content-length")
        ):
            return Response(status_code=413, content='{"detail":"files_too_large"}',
                            media_type="application/json")
        return await call_next(request)

    admin_auth = [Depends(verify_admin_access)]

    # Include routers
    app.include_router(health_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(webhook_router, prefix="/api/v1")
    app.include_router(instagram_router, prefix="/api/v1")
    # Telegram Mini App: the page is public, its API checks Telegram's signed initData
    app.include_router(webapp_page_router)
    app.include_router(webapp_router, prefix="/api/v1")
    app.include_router(case_status_page_router)
    app.include_router(case_status_router, prefix="/api/v1")
    app.include_router(crm_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(matters_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(crm_pro_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(dashboard_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(services_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(helplines_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(doc_templates_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(legal_codes_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(channels_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(transactions_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(chats_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(quick_replies_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(settings_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(push_content_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(lawyer_requests_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(law_updates_router, prefix="/api/v1", dependencies=admin_auth)
    app.include_router(quiz_router, prefix="/api/v1", dependencies=admin_auth)

    return app


app = create_app()
