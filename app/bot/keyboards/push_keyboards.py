"""Inline keyboards for push content (daily quiz, facts, settings) and lawyer deadlines."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from app.db.models.push import PUSH_KIND_DAILY_QUIZ, PUSH_KIND_DID_YOU_KNOW

QUIZ_OPTIONS: tuple[str, ...] = ("A", "B", "C", "D")

_LABELS: dict[str, dict[str, str]] = {
    PUSH_KIND_DAILY_QUIZ: {"uz": "Kunlik savol", "ru": "Вопрос дня"},
    PUSH_KIND_DID_YOU_KNOW: {"uz": "Bilasizmi?", "ru": "Знаете ли вы?"},
}


def _lang(lang: str) -> str:
    return "ru" if lang == "ru" else "uz"


def push_kind_label(kind: str, lang: str = "uz") -> str:
    """Human label for a push kind in the user's language."""
    return _LABELS[kind][_lang(lang)]


def quiz_answer_kb(question_id: int, lang: str = "uz") -> InlineKeyboardMarkup:
    """A/B/C/D answer buttons plus an opt-out button."""
    off = "🔕 Kunlik savollarni o'chirish" if _lang(lang) == "uz" else "🔕 Отключить вопросы дня"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=opt, callback_data=f"dq:{question_id}:{opt}")
                for opt in QUIZ_OPTIONS
            ],
            [InlineKeyboardButton(text=off, callback_data=f"push:off:{PUSH_KIND_DAILY_QUIZ}")],
        ]
    )


def fact_kb(lang: str = "uz") -> InlineKeyboardMarkup:
    """Opt-out button under a "Did you know?" fact."""
    off = "🔕 «Bilasizmi?»ni o'chirish" if _lang(lang) == "uz" else "🔕 Отключить «Знаете ли вы?»"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=off, callback_data=f"push:off:{PUSH_KIND_DID_YOU_KNOW}")]
        ]
    )


def push_settings_kb(states: dict[str, bool], lang: str = "uz") -> InlineKeyboardMarkup:
    """One toggle row per push kind, showing its current state."""
    rows = [
        [
            InlineKeyboardButton(
                text=f"{'✅' if enabled else '🔕'} {push_kind_label(kind, lang)}",
                callback_data=f"push:toggle:{kind}",
            )
        ]
        for kind, enabled in states.items()
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def deadline_item_kb(deadline_id: int, lang: str = "uz") -> InlineKeyboardMarkup:
    """Done / delete buttons for one deadline."""
    done, delete = ("✅ Bajarildi", "🗑 O'chirish") if _lang(lang) == "uz" else ("✅ Выполнено", "🗑 Удалить")
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=done, callback_data=f"dl:done:{deadline_id}"),
                InlineKeyboardButton(text=delete, callback_data=f"dl:del:{deadline_id}"),
            ]
        ]
    )
