"""How the bot introduces itself: openly, as the lawyer's AI assistant."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.chat_message import ChatMessage

_MARK = "🤖"

AI_NOTICE: dict[str, str] = {
    "uz": f"{_MARK} Men yurist Iqboljonning AI yordamchisiman. Yakuniy xulosani yuristning o'zi beradi.",
    "ru": f"{_MARK} Я ИИ-помощник юриста Икболжона. Окончательное заключение даёт сам юрист.",
}

_EN_NAME_PHRASES = ("what is your name", "what's your name", "who are you", "your name")
_RU_NAME_PHRASES = ("как вас зовут", "как тебя зовут", "ваше имя", "кто вы")


def name_reply(text: str, lang: str | None) -> str:
    """Answer to "what is your name / who are you"."""
    low = text.lower()
    if any(p in low for p in _EN_NAME_PHRASES):
        return (
            f"{_MARK} I am the AI assistant of the lawyer Iqboljon. The lawyer gives the final opinion. "
            "If you have a legal question, please describe it in detail."
        )
    if lang == "ru" or any(p in low for p in _RU_NAME_PHRASES):
        return f"{AI_NOTICE['ru']} Если у вас есть правовой вопрос, подробно опишите ситуацию."
    return f"{AI_NOTICE['uz']} Huquqiy savolingiz bo'lsa, batafsil yozib qoldiring."


async def with_first_notice(session: AsyncSession, user_id: int, text: str, lang: str | None) -> str:
    """Put the AI notice above the first automatic answer this client gets."""
    seen = await session.scalar(
        select(ChatMessage.id)
        .where(
            ChatMessage.user_id == user_id,
            ChatMessage.sender_type == "bot",
            ChatMessage.text.contains(_MARK),
        )
        .limit(1)
    )
    return text if seen else f"{AI_NOTICE['ru' if lang == 'ru' else 'uz']}\n\n{text}"
