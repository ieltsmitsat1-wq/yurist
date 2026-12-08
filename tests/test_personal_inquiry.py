"""Tests for the shared personal-question detector (false positives on legal questions)."""

import pytest

from app.services.ai.personal_inquiry import is_name_inquiry, is_personal_identity_inquiry


@pytest.mark.parametrize(
    "text",
    [
        "Necha yoshdan nikohdan o'tish mumkin?",
        "Pensiya yoshi nechada?",
        "Farzandim uchun aliment olmoqchiman",
        "Uylanganman, endi ajrashmoqchiman",
        "Shaxsiy ma'lumotlarim internetga tarqatildi, nima qilsam bo'ladi?",
        "Bir shaxsiy savolim bor edi",
        "Nechanchi yilda qabul qilingan bu qonun?",
        "Tug'ilgan yilim pasportda xato yozilgan",
        "Сколько лет дают за кражу?",
        "Дети остаются с кем после развода?",
        "Семья из 4 человек, как получить субсидию?",
        "Я женат 5 лет, хочу развестись",
        "Откуда вы знаете что суд откажет?",
        "How old must a child be to get custody choice?",
        "Meros kim uchun qoladi?",
        "Bu ishni kim ko'radi?",
    ],
)
def test_legal_questions_are_not_personal(text: str) -> None:
    assert is_personal_identity_inquiry(text) is False
    assert is_name_inquiry(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "Yoshingiz nechada?",
        "O'zingiz haqingizda gapiring",
        "Oʻzingiz haqingizda gapiring",
        "Uylanganmisiz?",
        "Farzandlaringiz bormi?",
        "Qayerdansiz?",
        "Qayerda yashaysiz?",
        "Nechi yilsiz",
        "Сколько вам лет?",
        "Вы женаты?",
        "У вас есть дети?",
        "Откуда вы?",
        "Are you married?",
        "Where are you from?",
        "Ёшингиз нечада?",
    ],
)
def test_personal_questions_are_detected(text: str) -> None:
    assert is_personal_identity_inquiry(text) is True


@pytest.mark.parametrize("text", ["Ismingiz nima?", "Ismingizni ayting", "kim u?", "Как вас зовут?"])
def test_name_questions_are_detected(text: str) -> None:
    assert is_name_inquiry(text) is True
    assert is_personal_identity_inquiry(text) is False
