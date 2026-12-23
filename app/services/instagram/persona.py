"""Skill 3: persona of the Instagram assistant (skill_persona).

The assistant answers openly as the AI assistant of the lawyer Iqboljon. This skill only
intercepts personal, non-legal questions; the persona itself is in the shared LLM prompt.
"""

from app.services.ai.personal_inquiry import is_personal_identity_inquiry
from app.utils.text import is_russian_text


class PersonaSkill:
    """Politely refuses questions about the lawyer's private life."""

    PERSONAL_QUESTION_REFUSAL_UZ = (
        "Afsusku shaxsiy savollaringizga javob bera olmayman. "
        "Agar huquqiy masalada savollaringiz bo'lsa batafsil yozib qoldiring."
    )

    PERSONAL_QUESTION_REFUSAL_RU = (
        "К сожалению, я не отвечаю на личные вопросы. "
        "Если у вас есть правовой вопрос, пожалуйста, опишите его подробно."
    )

    @classmethod
    def is_personal_question(cls, text: str) -> bool:
        """Check if message is inquiring about personal non-legal matters."""
        return bool(text) and is_personal_identity_inquiry(text)

    @classmethod
    def get_personal_question_response(cls, text: str) -> str:
        """Return standardized polite refusal for personal questions."""
        # Uzbek written in Cyrillic must not get the Russian reply.
        if is_russian_text(text):
            return cls.PERSONAL_QUESTION_REFUSAL_RU
        return cls.PERSONAL_QUESTION_REFUSAL_UZ
