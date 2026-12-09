"""Legal answers offer only phone or office consultation (sales focus)."""

import pytest

from app.bot.keyboards.keyboards import cta_keyboard
from app.db.models.service import Service
from app.services.ai.llm_client import LLMService, detect_service_cta_from_question
from app.services.consultation_offer import pick_consultation_service


@pytest.mark.parametrize(
    "question",
    [
        "Qarzimni qaytarmayapti, nima qilsam bo'ladi?",
        "Sudga da'vo ariza berish kerakmi?",
        "Aliment undirmoqchiman",
        "Shartnomani bekor qilsa bo'ladimi?",
        "Как взыскать долг по расписке?",
    ],
)
def test_legal_questions_get_phone_consultation(question: str) -> None:
    assert detect_service_cta_from_question(question) == "phone_consultation"


@pytest.mark.parametrize(
    "question",
    [
        "Ofisingizga borib maslahat olsam bo'ladimi?",
        "Siz bilan yuzma-yuz uchrashib gaplashmoqchiman",
        "Manzilingiz qayerda, qarz bo'yicha kelmoqchiman",
        "Хочу прийти к вам в офис по разводу",
        "Можно встретиться лично?",
    ],
)
def test_office_wish_gets_office_consultation(question: str) -> None:
    assert detect_service_cta_from_question(question) == "office_consultation"


@pytest.mark.parametrize(
    "question",
    [
        "Ofisdagi ishimdan noqonuniy bo'shatishdi",
        "Qarzdor bilan uchrashuvga kelmadi, endi nima qilay?",
        "Как подать встречный иск?",
        "Ofis ijarasi shartnomasini bekor qilsam bo'ladimi?",
    ],
)
def test_case_mentions_of_office_do_not_trigger_office_offer(question: str) -> None:
    assert detect_service_cta_from_question(question) == "phone_consultation"


def test_llm_office_choice_from_history_is_kept() -> None:
    raw = 'Javob.\n```json\n{"is_legal_case": true, "risk_level": "medium", "risk_score": 50, "cta_type": "office_consultation"}\n```'
    result = LLMService.__new__(LLMService)._parse_structured_response(raw, "uz", question="Aliment qancha bo'ladi?")
    assert result.cta_type == "office_consultation"


def test_audit_report_keeps_its_structure() -> None:
    raw = (
        "1. **Jarima bandi:** juda yuqori\n2. **Muddat:** aniq emas\n"
        '```json\n{"risk_level": "high", "risk_score": 70, "cta_type": "audit"}\n```'
    )
    result = LLMService.__new__(LLMService)._parse_structured_response(raw, "uz")
    assert "1. **Jarima bandi:**" in result.response_text
    assert result.cta_type == "audit"


def test_llm_claim_cta_is_overridden_for_legal_answers() -> None:
    raw = 'Javob matni.\n```json\n{"is_legal_case": true, "risk_level": "high", "risk_score": 80, "cta_type": "claim"}\n```'
    result = LLMService.__new__(LLMService)._parse_structured_response(raw, "uz", question="Qarz undirish")
    assert result.cta_type == "phone_consultation"


def test_non_legal_message_has_no_cta() -> None:
    raw = 'Salom!\n```json\n{"is_legal_case": false, "risk_level": "none", "risk_score": 0, "cta_type": "none"}\n```'
    result = LLMService.__new__(LLMService)._parse_structured_response(raw, "uz", question="Salom")
    assert result.cta_type == "none"


@pytest.mark.parametrize(
    ("cta", "callback"),
    [
        ("phone_consultation", "order_service:phone_consultation"),
        ("office_consultation", "order_service:office_consultation"),
    ],
)
def test_cta_keyboard_buttons(cta: str, callback: str) -> None:
    kb = cta_keyboard(cta, "uz")
    assert kb is not None
    assert kb.inline_keyboard[0][0].callback_data == callback


def _svc(sid: int, stype: str, title: str) -> Service:
    return Service(id=sid, service_type=stype, title_uz=title, title_ru=title, price="1", is_active=True)


def test_pick_office_and_phone_services() -> None:
    generic = _svc(1, "consultation", "📞 Shaxsiy advokat konsultatsiyasi")
    office = _svc(2, "consultation", "Malakali yurist va advokatdan ofisda ko'rishib konsultatsiya olish")
    phone = _svc(3, "consultation", "Telefon orqali konsultatsiya")
    claim = _svc(4, "claim", "Da'vo arizasi")

    services = [generic, office, phone, claim]
    assert pick_consultation_service(services, "office_consultation") is office
    assert pick_consultation_service(services, "phone_consultation") is phone
    # No dedicated phone service → generic non-office consultation
    assert pick_consultation_service([office, generic, claim], "phone_consultation") is generic
    # Only an office consultation exists → the phone button must not sell it
    assert pick_consultation_service([office, claim], "phone_consultation") is None
    # No office service → generic consultation
    assert pick_consultation_service([generic, claim], "office_consultation") is generic
