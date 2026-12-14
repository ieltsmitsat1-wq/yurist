"""Bot setup and router registration."""

import logging

from aiogram import Dispatcher

from app.bot.bot_instance import bot
from app.bot.handlers.business.messages import router as business_router
from app.bot.handlers.public.answer_review import router as answer_review_router
from app.bot.handlers.public.answer_tuning import router as answer_tuning_router
from app.bot.handlers.public.audit import router as audit_router
from app.bot.handlers.public.calculators import router as calculators_router
from app.bot.handlers.public.case_roadmap import router as case_roadmap_router
from app.bot.handlers.public.case_status import router as case_status_router
from app.bot.handlers.public.codes import router as codes_router
from app.bot.handlers.public.commands import router as commands_router
from app.bot.handlers.public.consent import router as consent_router
from app.bot.handlers.public.courts import router as courts_router
from app.bot.handlers.public.deadlines import router as deadlines_router
from app.bot.handlers.public.drafting import router as drafting_router
from app.bot.handlers.public.edited_messages import router as edited_messages_router
from app.bot.handlers.public.fines import router as fines_router
from app.bot.handlers.public.group import router as group_router
from app.bot.handlers.public.helplines import router as helplines_router
from app.bot.handlers.public.inquiry import router as inquiry_router
from app.bot.handlers.public.lawyer_request import router as lawyer_request_router
from app.bot.handlers.public.lawyer_tools import router as lawyer_tools_router
from app.bot.handlers.public.my_documents import router as my_documents_router
from app.bot.handlers.public.push import router as push_router
from app.bot.handlers.public.quiz import router as quiz_router
from app.bot.handlers.public.quiz_arena import router as quiz_arena_router
from app.bot.handlers.public.referral import router as referral_router
from app.bot.handlers.public.registration import router as registration_router
from app.bot.handlers.public.services import router as services_router
from app.bot.handlers.public.social_help import router as social_help_router
from app.bot.handlers.public.sos import router as sos_router
from app.bot.handlers.public.start import router as start_router
from app.bot.handlers.public.templates import router as templates_router
from app.bot.middlewares.chat_capture_middleware import (
    ChatCaptureMiddleware,
    ChatCaptureRequestMiddleware,
)
from app.bot.middlewares.consent_middleware import ConsentMiddleware
from app.bot.middlewares.db_middleware import DbSessionMiddleware
from app.bot.middlewares.mandatory_sub_middleware import MandatorySubscriptionMiddleware
from app.bot.middlewares.menu_gate_middleware import MenuGateMiddleware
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
    # Nothing else runs in a private chat until the current terms of use are accepted
    dp.message.outer_middleware(ConsentMiddleware())
    dp.callback_query.outer_middleware(ConsentMiddleware())
    # Save every client message / button press and every bot reply for the CRM, once the
    # terms are accepted (so it sits right after the consent gate, before anything can stop it)
    dp.message.outer_middleware(ChatCaptureMiddleware())
    dp.callback_query.outer_middleware(ChatCaptureMiddleware())
    bot.session.middleware(ChatCaptureRequestMiddleware())
    dp.message.outer_middleware(StateResetMiddleware())
    # After the FSM reset, so a blocked section press still leaves the current multi-step flow
    dp.message.outer_middleware(MenuGateMiddleware())
    dp.callback_query.outer_middleware(MenuGateMiddleware())
    dp.message.middleware(ThrottlingMiddleware(rate_limit_seconds=1.5))
    dp.message.middleware(MandatorySubscriptionMiddleware())
    dp.callback_query.middleware(MandatorySubscriptionMiddleware())

    # Routers
    dp.include_router(consent_router)  # terms of use: accept / decline / /rozilik
    dp.include_router(edited_messages_router)  # client edits -> CRM history
    dp.include_router(start_router)
    dp.include_router(registration_router)
    # Commands and multi-step sections run before the free-text matchers below.
    dp.include_router(commands_router)
    dp.include_router(drafting_router)
    dp.include_router(case_roadmap_router)  # «🧭 Mening ishim»: problem -> roadmap
    dp.include_router(calculators_router)  # «🧮 Kalkulyatorlar»: aliment (Oila kodeksi 99-modda)
    dp.include_router(fines_router)
    dp.include_router(my_documents_router)
    dp.include_router(case_status_router)  # «📂 Ishim holati»: client's case Mini App
    dp.include_router(templates_router)  # «📄 Ariza namunalari»: free DOCX templates
    dp.include_router(lawyer_request_router)
    dp.include_router(answer_review_router)  # «✅ Yurist tekshirsin» under AI answers
    dp.include_router(lawyer_tools_router)
    dp.include_router(answer_tuning_router)  # /sozlash: lawyers teach the bot
    dp.include_router(quiz_router)
    dp.include_router(quiz_arena_router)
    dp.include_router(services_router)
    dp.include_router(referral_router)
    dp.include_router(sos_router)
    dp.include_router(helplines_router)
    dp.include_router(social_help_router)  # «🤝 Ijtimoiy yordam»: help for women, girls and youth
    dp.include_router(audit_router)
    dp.include_router(push_router)
    dp.include_router(deadlines_router)
    dp.include_router(courts_router)  # «⚖️ Sudlar»: court directory from Google Sheets
    dp.include_router(codes_router)  # «📚 Kodekslar»: codes from Lex.uz as links and DOCX
    dp.include_router(group_router)  # F17: ordinary groups (mention / reply / commands); before inquiry
    dp.include_router(inquiry_router)  # inquiry text/voice handlers last to catch generic messages
    dp.include_router(business_router)  # Telegram Business mode

    _dispatcher_configured = True
    logger.info("Successfully registered all bot routers and middlewares")

