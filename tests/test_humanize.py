"""Humanizer strips AI tells without touching legal substance."""

from app.services.instagram.service import InstagramAutomationService
from app.utils.humanize import humanize_reply


def test_strips_markdown_and_lists() -> None:
    raw = (
        "Merosni **olti oy ichida** qabul qilish kerak.\n"
        "1. **Barcha merosxo'rlarning roziligi bilan:** notariusga borasiz\n"
        "2. Sud orqali muddatni tiklash"
    )
    out = humanize_reply(raw)
    assert "**" not in out
    assert "1." not in out and "2." not in out
    assert "olti oy ichida" in out
    assert "Sud orqali muddatni tiklash." in out


def test_removes_stock_openers_and_closers() -> None:
    out = humanize_reply("Ajoyib savol! Qarzni sud orqali undirsa bo'ladi. Umid qilamanki, bu sizga yordam beradi.")
    assert out == "Qarzni sud orqali undirsa bo'ladi."

    out_ru = humanize_reply("Отличный вопрос! Долг можно взыскать через суд. Надеюсь, это поможет.")
    assert out_ru == "Долг можно взыскать через суд."

    assert humanize_reply("Hurmatli mijoz, aliment sud orqali undiriladi.") == "Aliment sud orqali undiriladi."


def test_simplifies_officialese_but_keeps_article_numbers() -> None:
    out = humanize_reply("O'zbekiston Respublikasi Oila kodeksining 96-moddasiga muvofiq aliment to'lanadi.")
    assert out == "Oila kodeksining 96-moddasiga ko'ra aliment to'lanadi."


def test_replaces_em_dash_and_keeps_hyphenated_words() -> None:
    out = humanize_reply("Tilxat bo'lsa — ishingiz mustahkam, yuzma-yuz gaplashamiz.")
    assert "—" not in out
    assert "yuzma-yuz" in out


def test_plain_human_text_is_unchanged() -> None:
    text = "Tilxat bo'lsa, ishingiz ancha mustahkam. Qo'lingizda biror dalil bormi?"
    assert humanize_reply(text) == text


def test_russian_detection_does_not_catch_uzbek_cyrillic() -> None:
    from app.utils.text import is_russian_text

    assert is_russian_text("Ассалому алайкум, қарзимни қайтармаяпти") is False
    assert is_russian_text("Салом, алимент масаласи бор эди") is False
    assert is_russian_text("Сколько вам лет?") is True
    assert is_russian_text("Как взыскать долг по расписке?") is True
    assert is_russian_text("Qarzimni qaytarmayapti") is False


def test_instagram_fallback_is_not_robotic() -> None:
    out = InstagramAutomationService._build_template_answer(
        "O'zbekiston Respublikasi Fuqarolik Kodeksining 354-moddasiga muvofiq", {}
    )
    assert "Fuqarolik Kodeksining 354-moddasiga qarash kerak" in out
    assert "O'zbekiston Respublikasi" not in out
    assert "ta'minlanishi shart" not in out
    assert "?" in out  # asks a clarifying question like a real lawyer
    assert "telefon" in out

    office = InstagramAutomationService._build_template_answer("", {}, wants_office=True)
    assert "ofisda" in office
