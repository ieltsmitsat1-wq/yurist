"""Dangerous cases, unsourced articles, the AI introduction and sample contact data."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.bot.handlers.public import inquiry
from app.core.config import settings
from app.db.models.org_settings import SAMPLE_ADDRESS, SAMPLE_CARD_NUMBER, SAMPLE_PHONE, OrgSettings
from app.services import services_sheet
from app.services.ai.assistant_intro import AI_NOTICE, name_reply, with_first_notice
from app.services.ai.llm_client import LLMService
from app.services.ai.reply_guard import drop_unsourced_articles
from app.services.ai.urgent import is_urgent
from app.services.org_settings_service import OrgSettingsService
from app.services.payment_service import PaymentService


@pytest.mark.parametrize(
    "text",
    [
        "Akamni ushlab turishibdi, nima qilay?",
        "Ukamni qo'lga olishdi",
        "Uyimizda tintuv qilishyapti",
        "Menga jinoyat ishi ochishdi",
        "Tergovchi so\u02bbroqqa chaqirdi",
        "Erim meni urdi",
        "Ertaga sudim bor",
        "Ertaga soat 10 da sud bo'ladi",
        "Укамни қўлга олишди",
        "Моего брата задержали",
        "Муж меня избил",
        "Завтра у меня суд",
        "Меня вызвали на допрос",
    ],
)
def test_dangerous_situations_are_detected(text: str) -> None:
    assert is_urgent(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Aliment undirish uchun sudga qanday ariza beriladi?",
        "Zarplatani ushlab qolishdi, nima qilay?",
        "Pulni qo'lga oldim, tilxat yozaymi?",
        "Зарплату задержали на два месяца",
        "Ertaga shartnoma tuzmoqchiman",
        "Как подать иск в суд?",
        "Ijara shartnomasini bekor qilsa bo'ladimi?",
    ],
)
def test_ordinary_questions_are_not_urgent(text: str) -> None:
    assert is_urgent(text) is False


async def test_urgent_question_never_reaches_the_ai() -> None:
    client = MagicMock()
    client.aio.models.generate_content = AsyncMock()
    result = await LLMService(client=client).analyze_legal_inquiry("Akamni hibsga olishdi", language="uz")

    client.aio.models.generate_content.assert_not_called()
    assert result.urgent is True and result.cta_type == "none" and result.risk_level == "high"
    assert "102" in result.response_text and "modda" not in result.response_text


def test_article_without_a_source_is_dropped() -> None:
    text = "Ish haqi o'z vaqtida to'lanadi. Mehnat kodeksining 999-moddasi shuni aytadi. Ariza yozing."
    cleaned, removed = drop_unsourced_articles(text, "Mehnat kodeksi (161-modda)", "uz")
    assert "999" not in cleaned and len(removed) == 1
    assert "Ish haqi" in cleaned and "Ariza yozing." in cleaned and "yurist" in cleaned

    ru, ru_removed = drop_unsourced_articles("Согласно ст. 777 ГК это так. Напишите заявление.", "", "ru")
    assert "777" not in ru and "ГК" not in ru and "Напишите заявление." in ru and len(ru_removed) == 1


def test_article_found_in_the_law_base_stays() -> None:
    text = "Mehnat kodeksining 161-moddasi bo'yicha. Muddat 10 kun."
    assert drop_unsourced_articles(text, "Mehnat kodeksi (161-modda) [Lex.uz: u]", "uz") == (text, [])
    ru = "По ст. 356 договор действует."
    assert drop_unsourced_articles(ru, "Fuqarolik kodeksi (356-modda)", "ru") == (ru, [])


def test_name_reply_says_it_is_an_ai() -> None:
    assert "AI yordamchisi" in name_reply("Ismingiz nima?", "uz")
    assert "ИИ-помощник" in name_reply("Как вас зовут?", "uz")
    assert "AI assistant" in name_reply("What is your name?", "uz")


async def test_ai_notice_is_added_only_once() -> None:
    session = MagicMock()
    session.scalar = AsyncMock(side_effect=[None, 5])
    assert (await with_first_notice(session, 1, "Javob", "uz")).startswith(AI_NOTICE["uz"])
    assert await with_first_notice(session, 1, "Javob", "uz") == "Javob"


def test_sample_contacts_are_never_shown() -> None:
    sample = OrgSettings(
        card_number=SAMPLE_CARD_NUMBER, contact_phone=SAMPLE_PHONE, office_address=SAMPLE_ADDRESS
    )
    for org in (sample, OrgSettings()):
        assert OrgSettingsService.card_text(org) == "operator yuboradi"
        assert OrgSettingsService.phone_text(org) == "operator yozadi"
        assert OrgSettingsService.address_text(org) == "operator yuboradi"
    real = OrgSettings(card_number="8600 1", contact_phone="+998 90", office_address="Navoiy 1")
    assert OrgSettingsService.card_text(real) == "8600 1"
    assert OrgSettingsService.address_text(real) == "Navoiy 1"


async def test_no_sample_prices_when_a_sheet_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "SERVICES_SHEET_ID", "sheet")
    session = MagicMock()
    assert await PaymentService.seed_default_services(session) == 0
    session.add.assert_not_called()


async def test_empty_sheet_keeps_the_last_good_prices(monkeypatch: pytest.MonkeyPatch) -> None:
    good = [services_sheet.SheetService(name="Ariza", price="100 000", region="")]
    monkeypatch.setattr(settings, "SERVICES_SHEET_ID", "sheet")
    monkeypatch.setattr(services_sheet, "_cache", (-services_sheet.CACHE_TTL_SECONDS * 2, good))
    monkeypatch.setattr(services_sheet, "_download", AsyncMock(return_value=""))
    assert await services_sheet.load_rows() == good


async def test_urgent_alert_goes_to_the_lawyer_when_the_group_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ADMIN_GROUP_ID", -100)
    monkeypatch.setattr(settings, "LAWYER_TELEGRAM_ID", 7)
    bot = MagicMock()
    bot.send_message = AsyncMock(side_effect=[RuntimeError("no group"), None])
    user = MagicMock(full_name="A", phone_number=None)
    await inquiry.notify_admin_high_risk(bot, user, "<b>yordam", 95)

    assert [c.kwargs["chat_id"] for c in bot.send_message.call_args_list] == [-100, 7]
    assert "&lt;b&gt;yordam" in bot.send_message.call_args.kwargs["text"]


async def test_staff_are_alerted_before_the_client_is_answered(monkeypatch: pytest.MonkeyPatch) -> None:
    """The alert is sent before the answer, so a failed answer cannot swallow it."""
    order: list[str] = []
    monkeypatch.setattr(inquiry, "notify_admin_high_risk", AsyncMock(side_effect=lambda *a: order.append("alert")))
    monkeypatch.setattr("app.services.lead_automation.on_sos", AsyncMock())
    monkeypatch.setattr(inquiry.ChatService, "log_message", AsyncMock())
    analysis = MagicMock(response_text="Qadamlar")
    monkeypatch.setattr(
        inquiry.inquiry_service, "process_text_inquiry", AsyncMock(return_value=(MagicMock(), analysis))
    )
    message = MagicMock()
    message.answer = AsyncMock(side_effect=lambda *a: order.append("answer"))
    session = MagicMock(commit=AsyncMock())
    await inquiry._answer_urgent(message, session, MagicMock(), MagicMock(), "Akamni hibsga olishdi", [])
    assert order == ["alert", "answer"]
