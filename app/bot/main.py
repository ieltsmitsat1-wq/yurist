"""Bot setup and router registration."""

import logging

from aiogram import Dispatcher

from app.bot.handlers.business.messages import router as business_router
from app.bot.handlers.public.answer_tuning import router as answer_tuning_router
from app.bot.handlers.public.audit import router as audit_router
from app.bot.handlers.public.commands import router as commands_router
from app.bot.handlers.public.deadlines import router as deadlines_router
from app.bot.handlers.public.drafting import router as drafting_router
from app.bot.handlers.public.finance import router as finance_router
from app.bot.handlers.public.fines import router as fines_router
from app.bot.handlers.public.group import router as group_router
from app.bot.handlers.public.helplines import router as helplines_router
from app.bot.handlers.public.hr import router as hr_router
from app.bot.handlers.public.inquiry import router as inquiry_router
from app.bot.handlers.public.investor import router as investor_router
from app.bot.handlers.public.jobs import router as jobs_router
from app.bot.handlers.public.lawyer_request import router as lawyer_request_router
from app.bot.handlers.public.lawyer_tools import router as lawyer_tools_router
from app.bot.handlers.public.my_documents import router as my_documents_router
from app.bot.handlers.public.push import router as push_router
from app.bot.handlers.public.quiz import router as quiz_router
from app.bot.handlers.public.quiz_arena import router as quiz_arena_router
from app.bot.handlers.public.referral import router as referral_router
from app.bot.handlers.public.registration import router as registration_router
from app.bot.handlers.public.sections import router as sections_router
from app.bot.handlers.public.services import router as services_router
from app.bot.handlers.public.sos import router as sos_router
from app.bot.handlers.public.start import router as start_router
from app.bot.handlers.public.tax import router as tax_router
from app.bot.handlers.public.teacher import router as teacher_router
from app.bot.handlers.public.university import router as university_router
from app.bot.middlewares.db_middleware import DbSessionMiddleware
from app.bot.middlewares.mandatory_sub_middleware import MandatorySubscriptionMiddleware
from app.bot.middlewares.state_reset_middleware import StateResetMiddleware
from app.bot.middlewares.throttling_middleware import ThrottlingMiddleware
from app.bot.middlewares.user_middleware import UserContextMiddleware

logger = logging.getLogger(__name__)

_dispatcher_configured: bool = False


def setup_bot_dispatcher(dp: Dispatcher) -> None:
    """Register all middlewares and routers on the Dispatcher idempotently."""
    global _dispatcher_configured
    if _dispatcher_configured:
        return

    # Middlewares
    dp.update.outer_middleware(DbSessionMiddleware())
    dp.update.outer_middleware(UserContextMiddleware())
    dp.message.outer_middleware(StateResetMiddleware())
    dp.message.middleware(ThrottlingMiddleware(rate_limit_seconds=1.5))
    dp.message.middleware(MandatorySubscriptionMiddleware())
    dp.callback_query.middleware(MandatorySubscriptionMiddleware())

    # Routers
    dp.include_router(start_router)
    dp.include_router(registration_router)
    # Commands and multi-step sections run before the free-text matchers below.
    dp.include_router(commands_router)
    dp.include_router(drafting_router)
    dp.include_router(fines_router)
    dp.include_router(my_documents_router)
    dp.include_router(lawyer_request_router)
    dp.include_router(lawyer_tools_router)
    dp.include_router(answer_tuning_router)  # /sozlash: lawyers teach the bot
    dp.include_router(quiz_router)
    dp.include_router(quiz_arena_router)
    dp.include_router(services_router)
    dp.include_router(referral_router)
    dp.include_router(sos_router)
    dp.include_router(helplines_router)
    dp.include_router(audit_router)
    dp.include_router(push_router)
    dp.include_router(deadlines_router)
    dp.include_router(finance_router)
    dp.include_router(hr_router)
    dp.include_router(jobs_router)
    dp.include_router(investor_router)
    dp.include_router(teacher_router)
    dp.include_router(university_router)
    dp.include_router(tax_router)
    dp.include_router(sections_router)  # «Boshqa bo'limlar» main-menu hub
    dp.include_router(group_router)  # F17: ordinary groups (mention / reply / commands); before inquiry
    dp.include_router(inquiry_router)  # inquiry text/voice handlers last to catch generic messages
    dp.include_router(business_router)  # Telegram Business mode

    _dispatcher_configured = True
    logger.info("Successfully registered all bot routers and middlewares")

