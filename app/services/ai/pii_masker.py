"""Local PII (Personally Identifiable Information) Redaction Service.

Passport, PINFL (JShShIR), phone and card numbers never leave the server in AI prompts.
``PIIVault`` swaps each value for a numbered placeholder before the prompt is sent and puts
the real value back into the model's answer, so a drafted document or a reply to the client
still carries the client's own data while the AI provider only sees ``[PASSPORT_1]``.
"""

import re

_NOT_DIGIT_BEFORE = r"(?<![\d+])"
_NOT_DIGIT_AFTER = r"(?!\d)"

# Mobile and landline operator codes used in Uzbekistan (the two digits after +998).
_OPERATOR_CODES = (
    "20|33|50|55|61|62|65|66|67|69|70|71|72|73|74|75|76|77|78|79|"
    "88|90|91|93|94|95|97|98|99"
)


class PIIMasker:
    """Sanitizes sensitive personal data prior to LLM submission (OWASP & Security Rules)."""

    # Credit cards (16 digits with optional spaces or dashes)
    CARD_REGEX = re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b")

    # PINFL / JShShIR (14 digits starting with 1-6)
    PINFL_REGEX = re.compile(r"\b[1-6]\d{13}\b")

    # Uzbek passport / ID card (2 Latin letters + 7 digits)
    PASSPORT_REGEX = re.compile(r"\b[A-Za-z]{2}\s?\d{7}\b")

    # Phone numbers (Uzbekistan formats). A bare run of 9 digits is only a phone when it starts
    # with an operator code, so sums such as "150000000 so'm" stay readable for legal answers.
    PHONE_REGEX = re.compile(
        _NOT_DIGIT_BEFORE
        + r"(?:"
        + r"\+?998[\s.-]?\(?\d{2}\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}"
        + r"|\(?(?:" + _OPERATOR_CODES + r")\)?[\s.-]\d{3}[\s.-]?\d{2}[\s.-]?\d{2}"
        + r"|(?:" + _OPERATOR_CODES + r")\d{7}"
        + r")"
        + _NOT_DIGIT_AFTER
    )

    # Order matters: longer numbers first so a card is not read as a phone.
    PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
        ("CARD", CARD_REGEX),
        ("PINFL", PINFL_REGEX),
        ("PASSPORT", PASSPORT_REGEX),
        ("PHONE", PHONE_REGEX),
    )

    @classmethod
    def redact(cls, text: str) -> str:
        """Mask passport, phone, PINFL, and card numbers with redaction placeholders."""
        if not text:
            return ""
        sanitized = text
        for kind, pattern in cls.PATTERNS:
            sanitized = pattern.sub(f"[{kind}_REDACTED]", sanitized)
        return sanitized

    @classmethod
    def redact_financial(cls, text: str) -> str:
        """Redact only financial data (credit card numbers)."""
        if not text:
            return ""
        return cls.CARD_REGEX.sub("[CARD_REDACTED]", text)


class PIIVault:
    """Reversible masking for one AI request.

    ``mask`` replaces each personal number with a placeholder such as ``[PHONE_1]`` (the same
    value always gets the same placeholder); ``unmask`` restores the values in the answer.
    Card numbers are never restored: nothing the AI writes should carry a card number.
    """

    _RESTORABLE = frozenset({"PINFL", "PASSPORT", "PHONE"})

    def __init__(self) -> None:
        self._by_value: dict[tuple[str, str], str] = {}
        self._by_token: dict[str, str] = {}
        self._counts: dict[str, int] = {}

    def _token_for(self, kind: str, value: str) -> str:
        key = (kind, value)
        token = self._by_value.get(key)
        if token is None:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            token = f"[{kind}_{self._counts[kind]}]"
            self._by_value[key] = token
            if kind in self._RESTORABLE:
                self._by_token[token] = value
        return token

    def _replace(self, kind: str, pattern: re.Pattern[str], text: str) -> str:
        return pattern.sub(lambda match: self._token_for(kind, match.group(0)), text)

    def mask(self, text: str | None) -> str:
        """Replace personal numbers in ``text`` with placeholders kept in this vault."""
        if not text:
            return ""
        masked = text
        for kind, pattern in PIIMasker.PATTERNS:
            masked = self._replace(kind, pattern, masked)
        return masked

    def unmask(self, text: str | None) -> str:
        """Put the real values back in place of this vault's placeholders."""
        if not text or not self._by_token:
            return text or ""
        restored = text
        for token, value in self._by_token.items():
            restored = restored.replace(token, value)
        return restored
