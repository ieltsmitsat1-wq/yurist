"""Central facade orchestrating all 9 Instagram DM Automation skills."""

import hmac
import logging
import random
import re
import time
from typing import Any

import httpx

from app.bot.bot_instance import bot
from app.core.config import DEFAULT_INSTAGRAM_VERIFY_TOKEN, settings
from app.services.access_service import AccessService
from app.services.ai.assistant_intro import AI_NOTICE, with_first_notice
from app.services.ai.complexity_router import ComplexityRouter
from app.services.ai.llm_client import LLMService, detect_service_cta_from_question
from app.services.ai.urgent import urgent_steps
from app.services.group_notification_service import GroupNotificationService
from app.services.instagram.audio_stt import MultimodalVoiceDMSkill
from app.services.instagram.comment_to_dm import CommentToDMSkill
from app.services.instagram.contact_capture import ContactCapture24hSkill
from app.services.instagram.graph import graph_base_url, uses_instagram_login_token
from app.services.instagram.human_handoff import HumanAgentHandoffSkill
from app.services.instagram.intake_triage import LegalIntakeTriageSkill, RiskLevel
from app.services.instagram.lead_conversion import LeadConversionSkill
from app.services.instagram.lexuz_rag import LexUzRAGSkill
from app.services.instagram.persistence import InstagramPersistenceService
from app.services.instagram.persona import PersonaSkill
from app.services.instagram.policy_enforcer import MetaPolicyEnforcerSkill
from app.services.instagram.triggers import StoryAndAdsTriggerSkill
from app.services.lead_automation import on_sos
from app.utils.humanize import humanize_reply
from app.utils.text import is_russian_text

logger = logging.getLogger(__name__)

# Instagram voice notes are served from Meta's CDN; nothing else is downloaded.
_META_MEDIA_HOST_ROOTS = ("fbcdn.net", "fbsbx.com", "cdninstagram.com")
_MAX_AUDIO_BYTES = 10 * 1024 * 1024

# Fallback (no-LLM) phrasing is varied so repeat clients don't see the same text.
_TEMPLATE_OPENERS = (
    "Yozganingizni o'qidim.",
    "Vaziyatingizni tushundim.",
    "Savolingizni ko'rdim.",
)
_TEMPLATE_DETAIL_QUESTIONS = (
    "Aniq javob berishim uchun ayting-chi: bu qachon bo'lgan va qo'lingizda qanday hujjat bor?",
    "To'g'ri yo'l ko'rsatishim uchun biroz batafsilroq yozing: nima bo'ldi va qachon?",
    "Aniqroq aytishim uchun bitta narsani bilishim kerak: bu borada yozma hujjat yoki tilxat bormi?",
)


class InstagramAutomationService:
    """Orchestrates all 9 Instagram DM and Comment Automation skills."""

    def __init__(
        self,
        comment_skill: CommentToDMSkill | None = None,
        contact_skill: ContactCapture24hSkill | None = None,
        persona_skill: PersonaSkill | None = None,
        triage_skill: LegalIntakeTriageSkill | None = None,
        rag_skill: LexUzRAGSkill | None = None,
        voice_skill: MultimodalVoiceDMSkill | None = None,
        handoff_skill: HumanAgentHandoffSkill | None = None,
        policy_skill: MetaPolicyEnforcerSkill | None = None,
        conversion_skill: LeadConversionSkill | None = None,
        trigger_skill: StoryAndAdsTriggerSkill | None = None,
    ) -> None:
        self.comment_skill = comment_skill or CommentToDMSkill()
        self.contact_skill = contact_skill or ContactCapture24hSkill()
        self.persona_skill = persona_skill or PersonaSkill()
        self.triage_skill = triage_skill or LegalIntakeTriageSkill()
        self.rag_skill = rag_skill or LexUzRAGSkill()
        self._llm = LLMService()
        self._router = ComplexityRouter()
        self.voice_skill = voice_skill or MultimodalVoiceDMSkill()
        self.handoff_skill = handoff_skill or HumanAgentHandoffSkill()
        self.policy_skill = policy_skill or MetaPolicyEnforcerSkill()
        self.conversion_skill = conversion_skill or LeadConversionSkill()
        self.trigger_skill = trigger_skill or StoryAndAdsTriggerSkill()
        self._resolved_business_account_id: str | None = None
        self._diagnostics: dict[str, Any] = {
            "webhook_events": 0,
            "webhook_requests": 0,
            "last_webhook_object": None,
            "last_webhook_fields": [],
            "last_webhook_signature_valid": None,
            "direct_messages": 0,
            "last_inbound_sender": None,
            "last_inbound_text": None,
            "last_outbound_success": None,
            "last_graph_error": None,
            "resolved_account_id": None,
        }

    def get_diagnostics(self) -> dict[str, Any]:
        """Return non-sensitive Instagram integration diagnostics."""
        return {
            **self._diagnostics,
            "resolved_account_id": self._resolved_business_account_id,
        }

    async def resolve_account_diagnostics(self) -> dict[str, Any]:
        """Check Graph API token access and linked accounts without exposing the token."""
        if not settings.INSTAGRAM_ACCESS_TOKEN:
            return {
                "graph_token_configured": False,
                "graph_me_status": None,
                "linked_accounts": [],
            }

        headers = {"Authorization": f"Bearer {settings.INSTAGRAM_ACCESS_TOKEN}"}
        is_ig_token = uses_instagram_login_token()
        result: dict[str, Any] = {
            "graph_token_configured": True,
            "graph_token_type": "instagram_login" if is_ig_token else "facebook",
            "graph_me_status": None,
            "linked_accounts": [],
        }
        base_url = graph_base_url()
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                me_response = await client.get(
                    f"{base_url}/{settings.INSTAGRAM_GRAPH_API_VERSION}/me",
                    headers=headers,
                    params={"fields": "user_id,username"} if is_ig_token else None,
                )
                result["graph_me_status"] = me_response.status_code
                if is_ig_token:
                    if me_response.status_code == 200:
                        me_data = me_response.json()
                        result["linked_accounts"] = [
                            {
                                "page_id": "",
                                "page_name": "",
                                "instagram_account_id": str(me_data.get("user_id") or ""),
                                "instagram_username": str(me_data.get("username") or ""),
                            }
                        ]
                    return result

                accounts_response = await client.get(
                    f"https://graph.facebook.com/{settings.INSTAGRAM_GRAPH_API_VERSION}/me/accounts",
                    headers=headers,
                    params={"fields": "id,name,instagram_business_account{id,name,username}"},
                )
                if accounts_response.status_code == 200:
                    result["linked_accounts"] = [
                        {
                            "page_id": str(page.get("id") or ""),
                            "page_name": str(page.get("name") or ""),
                            "instagram_account_id": str(
                                (page.get("instagram_business_account") or {}).get("id") or ""
                            ),
                            "instagram_username": str(
                                (page.get("instagram_business_account") or {}).get("username") or ""
                            ),
                        }
                        for page in accounts_response.json().get("data") or []
                    ]
            except Exception as exc:  # noqa: BLE001
                result["graph_error"] = str(exc)
        return result

    def record_webhook_request(self) -> None:
        """Record a webhook delivery attempt without exposing request credentials."""
        self._diagnostics["webhook_requests"] += 1

    def record_webhook_signature(self, valid: bool) -> None:
        """Record whether the webhook HMAC signature was accepted."""
        self._diagnostics["last_webhook_signature_valid"] = valid

    def record_webhook_payload(self, body: dict[str, Any]) -> None:
        """Record non-sensitive webhook object and field names."""
        entries = body.get("entry") or []
        fields: list[str] = []
        shapes: list[dict[str, Any]] = []
        for entry in entries:
            for change in entry.get("changes") or []:
                field = str(change.get("field") or "")
                if field:
                    fields.append(field)
            for event in entry.get("messaging") or []:
                fields.append("messages")
                message = event.get("message") or {}
                shapes.append(
                    {
                        "entry_id": str(entry.get("id") or ""),
                        "sender_id": str((event.get("sender") or {}).get("id") or ""),
                        "recipient_id": str((event.get("recipient") or {}).get("id") or ""),
                        "event_keys": sorted(event.keys()),
                        "message_keys": sorted(message.keys()) if isinstance(message, dict) else [],
                        "is_echo": bool(isinstance(message, dict) and message.get("is_echo")),
                    }
                )
        self._diagnostics["last_messaging_shapes"] = shapes[-5:]
        self._diagnostics["last_webhook_object"] = str(body.get("object") or "")
        self._diagnostics["last_webhook_fields"] = list(dict.fromkeys(fields))

    def verify_webhook(self, mode: str | None, token: str | None, challenge: str | None) -> str | None:
        """Verify Meta Webhook subscription token and return challenge string if valid."""
        expected = settings.INSTAGRAM_VERIFY_TOKEN
        if settings.is_production and expected == DEFAULT_INSTAGRAM_VERIFY_TOKEN:
            logger.error(
                "Meta webhook verification refused: INSTAGRAM_VERIFY_TOKEN is the public default. "
                "Set your own value in Railway Variables."
            )
            return None
        if mode == "subscribe" and token and expected and hmac.compare_digest(token, expected):
            logger.info("Meta webhook verified successfully")
            return challenge
        logger.warning("Meta webhook verification failed: mode=%s, token mismatch", mode)
        return None

    async def handle_comment_event(
        self,
        comment_data: dict[str, Any],
        redis_client: Any | None = None,
    ) -> bool:
        """Process an incoming comment from Meta feed webhook."""
        comment_id = str(comment_data.get("id") or comment_data.get("comment_id") or "")
        comment_text = str(comment_data.get("text") or comment_data.get("message") or "")

        if not comment_id or not comment_text:
            return False

        # Skill 1: Comment-to-DM keyword detection
        if not self.comment_skill.matches_comment(comment_text):
            return False

        can_send = await self.comment_skill.can_send_private_reply(comment_id, redis_client)
        if not can_send:
            return False

        payload = self.comment_skill.build_private_reply_payload(comment_id)
        success = await self._send_meta_request(
            endpoint=payload["endpoint"],
            method=payload["method"],
            json_body=payload["body"],
            redis_client=redis_client,
        )

        if success:
            await self.comment_skill.mark_reply_sent(comment_id, redis_client)
            logger.info("Private reply sent for comment %s", comment_id)

        return success

    async def handle_direct_message(
        self,
        sender_id: str,
        message_data: dict[str, Any],
        redis_client: Any | None = None,
        db_session: Any | None = None,
        event_data: dict[str, Any] | None = None,
    ) -> list[str]:
        """Process an incoming Instagram Direct Message (text, voice, stories, or ad referrals)."""
        start_time = time.time()
        self._diagnostics["webhook_events"] += 1
        self._diagnostics["direct_messages"] += 1
        self._diagnostics["last_inbound_sender"] = sender_id
        self._diagnostics["last_inbound_text"] = (
            str(message_data.get("text") or "")[:200]
            or ("[attachment]" if message_data.get("attachments") else None)
        )

        # Skill 7: Check if lawyer manual takeover pause is active
        if redis_client is not None:
            is_paused = await self.handoff_skill.is_ai_paused(sender_id, redis_client)
            if is_paused:
                logger.info("AI is paused for user %s due to lawyer takeover. Skipping", sender_id)
                return []

        # Team members (lawyer/admin) on Instagram are not clients: log the message, no AI reply
        if db_session is not None and await self._is_team_member(sender_id, message_data, db_session):
            return []

        # Skill 2: Update 24h inbound activity window
        last_inbound = await self.contact_skill.update_inbound_activity(sender_id, redis_client)

        # Database Persistence: Get or create Instagram user
        db_user = None
        if db_session is not None:
            try:
                db_user = await InstagramPersistenceService.get_or_create_user(
                    session=db_session,
                    instagram_id=sender_id,
                )
            except Exception as e:  # noqa: BLE001
                logger.error("DB persistence error on fetching user %s: %s", sender_id, e)

        # Skill 10: Check for Instagram Story Mention
        if self.trigger_skill.is_story_mention(message_data):
            story_resp = self.trigger_skill.get_story_mention_response()
            chunks = await self._dispatch_response_chunks(sender_id, story_resp, last_inbound, redis_client, start_time)
            if db_session is not None and db_user is not None:
                try:
                    await InstagramPersistenceService.record_inbound_message(
                        session=db_session,
                        user=db_user,
                        text="[Story Mention]",
                        message_type="story_mention",
                        instagram_message_id=str(message_data.get("mid") or ""),
                    )
                    for chunk in chunks:
                        await InstagramPersistenceService.record_outbound_message(
                            session=db_session,
                            user=db_user,
                            text=chunk,
                            sender_type="bot",
                        )
                    await db_session.commit()
                except Exception as e:  # noqa: BLE001
                    logger.error("DB error recording story mention: %s", e)
            return chunks

        # Extract text or process audio voice DM
        user_text = message_data.get("text") or ""
        attachments = message_data.get("attachments") or []

        # Skill 10: Check Click-to-Direct Ad Referral
        ad_referral = self.trigger_skill.extract_ad_referral(message_data, event_data)
        if ad_referral and not user_text and not attachments:
            ad_resp = self.trigger_skill.get_ad_referral_greeting(ad_referral.get("ad_title"))
            chunks = await self._dispatch_response_chunks(sender_id, ad_resp, last_inbound, redis_client, start_time)
            if db_session is not None and db_user is not None:
                try:
                    await InstagramPersistenceService.record_inbound_message(
                        session=db_session,
                        user=db_user,
                        text=f"[Ad Click: {ad_referral.get('ad_title') or ad_referral.get('ad_id')}]",
                        message_type="ad_referral",
                        instagram_message_id=str(message_data.get("mid") or ""),
                    )
                    for chunk in chunks:
                        await InstagramPersistenceService.record_outbound_message(
                            session=db_session,
                            user=db_user,
                            text=chunk,
                            sender_type="bot",
                        )
                    await db_session.commit()
                except Exception as e:  # noqa: BLE001
                    logger.error("DB error recording ad referral greeting: %s", e)
            return chunks

        # Skill 6: Multimodal Voice DM processing
        if not user_text and attachments:
            for att in attachments:
                if self.voice_skill.is_voice_attachment(att):
                    audio_url = self.voice_skill.extract_audio_url(att)
                    if audio_url:
                        user_text = await self._download_and_transcribe_audio(audio_url)
                        break

        if not user_text:
            return []

        # Database Persistence: Log inbound message
        if db_session is not None and db_user is not None:
            try:
                await InstagramPersistenceService.record_inbound_message(
                    session=db_session,
                    user=db_user,
                    text=user_text,
                    message_type="voice" if (not message_data.get("text") and attachments) else "text",
                    instagram_message_id=str(message_data.get("mid") or ""),
                )
            except Exception as e:  # noqa: BLE001
                logger.error("DB persistence error on inbound message: %s", e)

        # Skill 2: Check for phone number in user text
        extracted_phone = self.contact_skill.extract_uz_phone(user_text)
        if extracted_phone:
            if redis_client is not None:
                await redis_client.set(f"ig_user_phone:{sender_id}", extracted_phone, ex=86400 * 30)
            if db_session is not None and db_user is not None:
                try:
                    db_user = await InstagramPersistenceService.update_user_contact(
                        session=db_session,
                        user=db_user,
                        phone_number=extracted_phone,
                    )
                    # Phase 6: Notify Telegram supergroup forum / admin group
                    await GroupNotificationService.notify_instagram_lead(
                        bot=bot,
                        session=db_session,
                        user=db_user,
                        message_text=user_text,
                    )
                except Exception as e:  # noqa: BLE001
                    logger.error("DB persistence / Telegram alert error on phone update: %s", e)

        # Skill 3: Intercept personal non-legal questions
        if self.persona_skill.is_personal_question(user_text):
            response_text = self.persona_skill.get_personal_question_response(user_text)
            chunks = await self._dispatch_response_chunks(sender_id, response_text, last_inbound, redis_client, start_time)
            if db_session is not None and db_user is not None:
                try:
                    for chunk in chunks:
                        await InstagramPersistenceService.record_outbound_message(
                            session=db_session,
                            user=db_user,
                            text=chunk,
                            sender_type="bot",
                        )
                    await db_session.commit()
                except Exception as e:  # noqa: BLE001
                    logger.error("DB persistence error on personal question: %s", e)
            return chunks

        # Skill 4: Intake & Triage. A dangerous case is answered even with no free questions left.
        _category = self.triage_skill.detect_category(user_text)
        _risk_score, risk_level = self.triage_skill.calculate_risk_score(user_text)
        action_strategy = self.triage_skill.determine_action_strategy(risk_level)
        is_critical = risk_level == RiskLevel.CRITICAL

        # Skill 9: Check remaining free questions
        remaining = await self.conversion_skill.get_remaining_free_questions(sender_id, redis_client)
        if remaining <= 0 and not is_critical:
            upsell_msg = self.conversion_skill.get_exhausted_limit_message(
                is_russian=is_russian_text(user_text),
                wants_office=detect_service_cta_from_question(user_text) == "office_consultation",
            )
            chunks = await self._dispatch_response_chunks(sender_id, upsell_msg, last_inbound, redis_client, start_time)
            if db_session is not None and db_user is not None:
                try:
                    for chunk in chunks:
                        await InstagramPersistenceService.record_outbound_message(
                            session=db_session,
                            user=db_user,
                            text=chunk,
                            sender_type="bot",
                        )
                    await db_session.commit()
                except Exception as e:  # noqa: BLE001
                    logger.error("DB persistence error on exhausted limit: %s", e)
            return chunks

        # Deduct 1 free question
        if not is_critical:
            await self.conversion_skill.decrement_free_question(sender_id, redis_client)

        # If Critical SOS: Return immediate emergency protocol
        if is_critical:
            response_text = await self._with_ai_notice(
                urgent_steps("ru" if is_russian_text(user_text) else "uz"), user_text, db_session, db_user
            )
            chunks = await self._dispatch_response_chunks(sender_id, response_text, last_inbound, redis_client, start_time)
            if db_session is not None and db_user is not None:
                try:
                    await InstagramPersistenceService.record_inquiry(
                        session=db_session,
                        user=db_user,
                        question_text=user_text,
                        answer_text=response_text,
                        category=_category.value,
                        risk_level=risk_level.value,
                        risk_score=_risk_score,
                    )
                    for chunk in chunks:
                        await InstagramPersistenceService.record_outbound_message(
                            session=db_session,
                            user=db_user,
                            text=chunk,
                            sender_type="bot",
                        )
                    await on_sos(db_session, db_user, user_text)
                    await db_session.commit()
                    # Phase 6: Urgent Telegram SOS Alert
                    await GroupNotificationService.notify_instagram_sos(
                        bot=bot,
                        session=db_session,
                        user=db_user,
                        question=user_text,
                        risk_score=_risk_score,
                        risk_level=risk_level.value,
                    )
                except Exception as e:  # noqa: BLE001
                    logger.error("DB persistence / Telegram alert error on SOS dispatch: %s", e)
            return chunks

        # If High Risk: Also trigger high-priority Telegram alert for lawyer attention
        if risk_level == RiskLevel.HIGH and db_session is not None and db_user is not None:
            try:
                await on_sos(db_session, db_user, user_text)
                await db_session.commit()
                await GroupNotificationService.notify_instagram_sos(
                    bot=bot,
                    session=db_session,
                    user=db_user,
                    question=user_text,
                    risk_score=_risk_score,
                    risk_level=risk_level.value,
                )
            except Exception as e:  # noqa: BLE001
                logger.warning("Failed sending high-risk Instagram alert: %s", e)

        # Skill 5: Lex.uz RAG retrieval
        articles = await self.rag_skill.retrieve_top_articles(user_text, limit=3, db_session=db_session)
        _rag_context = self.rag_skill.build_rag_context_block(articles)

        # Generate response using LLM or curated legal synthesis
        top_art = articles[0] if articles else None
        citation = ""
        if top_art and top_art.get("article"):
            citation = self.rag_skill.format_citation(
                top_art.get("code", "Fuqarolik Kodeksi"),
                top_art.get("article", "modda"),
            )

        ai_text = await self._generate_ai_answer(user_text, _rag_context)
        if ai_text:
            response_text = ai_text
        else:
            response_text = self._build_template_answer(
                citation,
                action_strategy,
                wants_office=detect_service_cta_from_question(user_text) == "office_consultation",
            )

        clean_text = await self._with_ai_notice(response_text, user_text, db_session, db_user)

        # Skill 2: Add phone request if user hasn't provided one yet
        cached_phone = await redis_client.get(f"ig_user_phone:{sender_id}") if redis_client else None
        if not cached_phone and not extracted_phone:
            clean_text += f"\n\n{self.contact_skill.CONTACT_REQUEST_PROMPT}"

        return await self._finish_inquiry(
            sender_id, user_text, clean_text, last_inbound, redis_client, start_time,
            db_session, db_user, _category.value, risk_level.value, _risk_score,
        )

    @staticmethod
    async def _with_ai_notice(text: str, user_text: str, db_session: Any | None, db_user: Any | None) -> str:
        """Say once per client that an AI assistant is answering."""
        lang = "ru" if is_russian_text(user_text) else "uz"
        if db_session is None or db_user is None:
            return f"{AI_NOTICE[lang]}\n\n{text}"
        return await with_first_notice(db_session, db_user.id, text, lang)

    async def _is_team_member(
        self, sender_id: str, message_data: dict[str, Any], db_session: Any
    ) -> bool:
        """Return True (after saving the message) when the sender has a lawyer/admin role."""
        try:
            role = await AccessService.get_active_instagram_role(db_session, sender_id)
        except Exception as e:  # noqa: BLE001
            logger.error("Instagram role lookup failed for %s: %s", sender_id, e)
            return False
        if role is None:
            return False

        logger.info("Instagram sender %s has role %s; skipping client automation", sender_id, role)
        text = str(message_data.get("text") or "")
        if text:
            try:
                db_user = await InstagramPersistenceService.get_or_create_user(
                    session=db_session, instagram_id=sender_id
                )
                await InstagramPersistenceService.record_inbound_message(
                    session=db_session,
                    user=db_user,
                    text=text,
                    message_type="text",
                    instagram_message_id=str(message_data.get("mid") or ""),
                )
                await db_session.commit()
            except Exception as e:  # noqa: BLE001
                logger.error("DB error recording team member message: %s", e)
        return True

    async def _generate_ai_answer(self, user_text: str, rag_context: str | None) -> str:
        """Answer the client's question: complex ones with Claude, simple ones with Gemini."""
        try:
            complexity = await self._router.classify(user_text)
            logger.info("Instagram question routed as %s", complexity)
            analysis = await self._llm.analyze_legal_inquiry(
                question=user_text,
                language="uz",
                rag_context=rag_context or None,
                use_claude=complexity == "complex",
            )
            return str(analysis.response_text or "").strip()
        except Exception as e:  # noqa: BLE001
            logger.error("Instagram LLM answer failed, using template fallback: %s", e)
            return ""

    @staticmethod
    def _build_template_answer(
        citation: str, action_strategy: dict[str, Any], wants_office: bool = False
    ) -> str:
        """Fallback answer used only when the LLM is unavailable.

        It does not pretend to answer: it names the relevant article (if any), asks for
        the details a lawyer would ask for, and offers the right consultation.
        """
        opener = random.choice(_TEMPLATE_OPENERS)
        # "O'zbekiston Respublikasi Fuqarolik Kodeksining 354-moddasiga muvofiq"
        # → "Fuqarolik Kodeksining 354-moddasiga"
        article = re.sub(r"\s+(?:muvofiq|ko'ra)$", "", humanize_reply(citation)) if citation else ""
        body = (
            f"{opener} Bu masala bo'yicha {article} qarash kerak bo'ladi. "
            if article
            else f"{opener} "
        )
        body += random.choice(_TEMPLATE_DETAIL_QUESTIONS)

        if wants_office:
            offer = "Xohlasangiz, yurist bilan ofisda uchrashib, hujjatlaringizni ko'rib chiqish mumkin."
        elif action_strategy.get("upsell_type") in ("COURT_REPRESENTATION", "CONTRACT_AUDIT"):
            offer = "Vaziyat jiddiyroq ko'rinadi, yurist bilan telefon orqali gaplashib olganingiz ma'qul."
        else:
            offer = "Kerak bo'lsa, yurist bilan telefon orqali batafsil gaplashib olishingiz mumkin."
        return f"{body}\n\n{offer}"

    async def _finish_inquiry(
        self,
        sender_id: str,
        user_text: str,
        clean_text: str,
        last_inbound: float,
        redis_client: Any | None,
        start_time: float,
        db_session: Any | None,
        db_user: Any | None,
        category: str,
        risk_level: str,
        risk_score: int,
    ) -> list[str]:
        """Send the answer and persist the inquiry with its outbound messages."""
        chunks = await self._dispatch_response_chunks(sender_id, clean_text, last_inbound, redis_client, start_time)

        # Database Persistence: Record inquiry and outbound messages
        if db_session is not None and db_user is not None:
            try:
                await InstagramPersistenceService.record_inquiry(
                    session=db_session,
                    user=db_user,
                    question_text=user_text,
                    answer_text=clean_text,
                    category=category,
                    risk_level=risk_level,
                    risk_score=risk_score,
                )
                for chunk in chunks:
                    await InstagramPersistenceService.record_outbound_message(
                        session=db_session,
                        user=db_user,
                        text=chunk,
                        sender_type="bot",
                    )
                await db_session.commit()
            except Exception as e:  # noqa: BLE001
                logger.error("DB persistence error on inquiry/outbound messages: %s", e)

        return chunks

    async def _dispatch_response_chunks(
        self,
        recipient_id: str,
        text: str,
        last_inbound_timestamp: float,
        redis_client: Any | None,
        start_time: float,
    ) -> list[str]:
        """Chunk outbound text to 1000 UTF-8 bytes and dispatch with Human Agent tag if needed."""
        # Skill 8: Payload chunking
        chunks = self.policy_skill.split_message_if_exceeds_limit(text)
        current_time = self.contact_skill.get_current_utc_timestamp()

        # Skill 7: Human agent tag check
        use_tag = self.handoff_skill.should_use_human_agent_tag(last_inbound_timestamp, current_time)

        for chunk in chunks:
            # Skill 8: Rate limit slot acquisition
            await self.policy_skill.acquire_rate_limit_slot(redis_client)

            payload = self.handoff_skill.build_outbound_payload(
                recipient_id=recipient_id,
                text=chunk,
                use_human_agent_tag=use_tag,
            )

            await self._send_instagram_message(
                payload=payload,
                redis_client=redis_client,
            )

        # Skill 8: SLA verification
        self.policy_skill.check_sla_compliance(start_time)
        return chunks

    async def _send_meta_request(
        self,
        endpoint: str,
        method: str = "POST",
        json_body: dict[str, Any] | None = None,
        redis_client: Any | None = None,
    ) -> bool:
        """Send authenticated HTTP request to Meta Graph API."""
        if not settings.INSTAGRAM_ACCESS_TOKEN:
            logger.error("INSTAGRAM_ACCESS_TOKEN is not configured")
            return False

        url = f"{graph_base_url()}{endpoint}"
        headers = {
            "Authorization": f"Bearer {settings.INSTAGRAM_ACCESS_TOKEN}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.request(method, url, json=json_body, headers=headers)
                if resp.status_code in (200, 201):
                    self._diagnostics["last_outbound_success"] = True
                    self._diagnostics["last_graph_error"] = None
                    return True

                response_text = resp.text[:500]
                self._diagnostics["last_outbound_success"] = False
                self._diagnostics["last_graph_error"] = {
                    "endpoint": endpoint,
                    "status": resp.status_code,
                    "response": response_text,
                }
                logger.error(
                    "Meta Graph API request failed: endpoint=%s status=%d response=%s",
                    endpoint,
                    resp.status_code,
                    response_text,
                )
                return False
        except Exception as e:  # noqa: BLE001
            self._diagnostics["last_outbound_success"] = False
            self._diagnostics["last_graph_error"] = {
                "endpoint": endpoint,
                "status": None,
                "response": str(e),
            }
            logger.error("Meta Graph API request error to %s: %s", url, e)
            return False

    async def resolve_instagram_business_account_id(self) -> str | None:
        """Resolve the connected Instagram Business/Professional account ID from linked Facebook Pages."""
        if self._resolved_business_account_id:
            return self._resolved_business_account_id
        if not settings.INSTAGRAM_ACCESS_TOKEN or uses_instagram_login_token():
            # Instagram Login tokens act as the account itself: /me/messages is the right endpoint.
            return None

        endpoint = (
            f"/{settings.INSTAGRAM_GRAPH_API_VERSION}/me/accounts"
            "?fields=instagram_business_account{id,name,username}"
        )
        url = f"https://graph.facebook.com{endpoint}"
        headers = {"Authorization": f"Bearer {settings.INSTAGRAM_ACCESS_TOKEN}"}

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url, headers=headers)
                if response.status_code != 200:
                    logger.error(
                        "Could not resolve Instagram account: status=%d response=%s",
                        response.status_code,
                        response.text[:500],
                    )
                    return None
                for page in response.json().get("data") or []:
                    account = page.get("instagram_business_account") or {}
                    account_id = str(account.get("id") or "")
                    if account_id:
                        self._resolved_business_account_id = account_id
                        settings.INSTAGRAM_BUSINESS_ACCOUNT_ID = account_id
                        self._diagnostics["resolved_account_id"] = account_id
                        logger.info("Resolved Instagram Business Account ID: %s", account_id)
                        return account_id
        except Exception as exc:  # noqa: BLE001
            logger.error("Instagram account resolution failed: %s", exc)
        return None

    @staticmethod
    def is_meta_media_url(url: str) -> bool:
        """Only https links on Meta's own media hosts are fetched (no internal addresses)."""
        try:
            parsed = httpx.URL(url)
        except Exception:  # noqa: BLE001
            return False
        host = (parsed.host or "").lower().rstrip(".")
        if parsed.scheme != "https" or not host:
            return False
        return any(host == root or host.endswith("." + root) for root in _META_MEDIA_HOST_ROOTS)

    async def _download_and_transcribe_audio(self, audio_url: str) -> str:
        """Download audio file from Meta CDN (size-capped) and transcribe."""
        if not self.is_meta_media_url(audio_url):
            logger.warning("Skipped Instagram audio from a non-Meta host: %s", audio_url[:200])
            return ""
        try:
            async with (
                httpx.AsyncClient(timeout=15.0, follow_redirects=True, max_redirects=3) as client,
                client.stream("GET", audio_url) as resp,
            ):
                if resp.status_code != 200 or not self.is_meta_media_url(str(resp.url)):
                    return ""
                chunks: list[bytes] = []
                size = 0
                async for chunk in resp.aiter_bytes():
                    size += len(chunk)
                    if size > _MAX_AUDIO_BYTES:
                        logger.warning("Instagram audio larger than %d bytes skipped", _MAX_AUDIO_BYTES)
                        return ""
                    chunks.append(chunk)
            return await self.voice_skill.transcribe_audio_bytes(b"".join(chunks))
        except Exception as e:  # noqa: BLE001
            logger.error("Failed downloading audio from %s: %s", audio_url[:200], e)
        return ""

    async def send_manual_lawyer_reply(
        self,
        sender_id: str,
        text: str,
        redis_client: Any | None = None,
        db_session: Any | None = None,
    ) -> bool:
        """Lawyer sends manual reply from web admin panel: sets 30-min AI pause, checks 24h window, sends."""
        # 1. Activate 30-min AI pause in Redis
        if redis_client is not None:
            await self.handoff_skill.set_lawyer_takeover(sender_id, redis_client)

        # 2. Check last inbound timestamp to determine if HUMAN_AGENT tag is needed
        last_inbound = 0.0
        if redis_client is not None:
            last_inbound = await self.contact_skill.get_last_inbound_timestamp(sender_id, redis_client) or 0.0
        now = time.time()
        use_tag = self.handoff_skill.should_use_human_agent_tag(last_inbound, now) if last_inbound > 0 else True

        payload = self.handoff_skill.build_outbound_payload(
            recipient_id=sender_id,
            text=text,
            use_human_agent_tag=use_tag,
        )

        success = await self._send_instagram_message(
            payload=payload,
            redis_client=redis_client,
        )

        if success and db_session is not None:
            try:
                db_user = await InstagramPersistenceService.get_or_create_user(
                    session=db_session,
                    instagram_id=sender_id,
                )
                await InstagramPersistenceService.record_outbound_message(
                    session=db_session,
                    user=db_user,
                    text=text,
                    sender_type="lawyer",
                )
                await db_session.commit()
            except Exception as e:  # noqa: BLE001
                logger.error("Failed recording manual lawyer reply to DB: %s", e)

        return success

    async def _send_instagram_message(
        self,
        payload: dict[str, Any],
        redis_client: Any | None = None,
    ) -> bool:
        """Send an Instagram message, using configured account/Page IDs when /me is unavailable."""
        endpoints: list[str] = []

        if settings.INSTAGRAM_PAGE_ID:
            endpoints.append(
                f"/{settings.INSTAGRAM_GRAPH_API_VERSION}/{settings.INSTAGRAM_PAGE_ID}/messages"
            )

        if (
            settings.INSTAGRAM_BUSINESS_ACCOUNT_ID
            and settings.INSTAGRAM_BUSINESS_ACCOUNT_ID != settings.INSTAGRAM_PAGE_ID
        ):
            endpoints.append(
                f"/{settings.INSTAGRAM_GRAPH_API_VERSION}/{settings.INSTAGRAM_BUSINESS_ACCOUNT_ID}/messages"
            )

        resolved_account_id = await self.resolve_instagram_business_account_id()
        if resolved_account_id:
            endpoints.append(
                f"/{settings.INSTAGRAM_GRAPH_API_VERSION}/{resolved_account_id}/messages"
            )

        endpoints.append(
            f"/{settings.INSTAGRAM_GRAPH_API_VERSION}/me/messages",
        )

        unique_endpoints = list(dict.fromkeys(endpoints))
        for endpoint in unique_endpoints:
            success = await self._send_meta_request(
                endpoint=endpoint,
                method="POST",
                json_body=payload,
                redis_client=redis_client,
            )
            if success:
                return True
        return False
