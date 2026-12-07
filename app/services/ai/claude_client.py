"""Thin async wrapper around the Anthropic Messages API with token/cost logging."""

import logging
from dataclasses import dataclass
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"

# USD per 1M tokens: (input, output, cache_read). Used only for cost logging.
_PRICES: dict[str, tuple[float, float, float]] = {
    "claude-sonnet-5-5": (2.0, 10.0, 0.10),
    "claude-opus-5-5": (4.0, 20.0, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
}


@dataclass
class ClaudeUsage:
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int

    @property
    def estimated_cost_usd(self) -> float:
        inp, out, cache_read = _PRICES.get(self.model, (0.0, 0.0, 0.0))
        return (
            self.input_tokens * inp
            + self.output_tokens * out
            + self.cache_read_tokens * cache_read
            + self.cache_write_tokens * inp * 1.25
        ) / 1_000_000


def _usage_from_response(model: str, response: Any) -> ClaudeUsage:
    usage = getattr(response, "usage", None)
    return ClaudeUsage(
        model=str(getattr(response, "model", None) or model),
        input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
        output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
        cache_read_tokens=int(getattr(usage, "cache_read_input_tokens", 0) or 0),
        cache_write_tokens=int(getattr(usage, "cache_creation_input_tokens", 0) or 0),
    )


def _extract_text(response: Any) -> str:
    parts = [
        str(block.text)
        for block in getattr(response, "content", None) or []
        if getattr(block, "type", None) == "text"
    ]
    return "".join(parts).strip()


class ClaudeClient:
    """Generates text with Claude; returns empty text on refusal so callers can fall back."""

    def __init__(self, client: Any | None = None) -> None:
        if client is not None:
            self.client = client
        else:
            from anthropic import AsyncAnthropic

            self.client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)

    async def generate(
        self,
        system: str,
        prompt: str,
        model: str | None = None,
        max_tokens: int | None = None,
        effort: str | None = None,
        purpose: str = "answer",
    ) -> str:
        """Run one Messages request; the stable system prompt is cached."""
        target_model = model or settings.CLAUDE_MODEL
        kwargs: dict[str, Any] = {
            "model": target_model,
            "max_tokens": max_tokens or settings.CLAUDE_MAX_TOKENS,
            "system": [
                {"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}
            ],
            "messages": [{"role": "user", "content": prompt}],
            "output_config": {"effort": effort or settings.CLAUDE_EFFORT},
        }
        if target_model.startswith(("claude-sonnet-5-5", "claude-opus-5-5")):
            kwargs["betas"] = [FALLBACK_BETA]
            kwargs["fallbacks"] = "default"
            response = await self.client.beta.messages.create(**kwargs)
        else:
            response = await self.client.messages.create(**kwargs)

        usage = _usage_from_response(target_model, response)
        logger.info(
            "claude_usage purpose=%s model=%s in=%d out=%d cache_read=%d cache_write=%d "
            "cost_usd=%.5f stop=%s",
            purpose,
            usage.model,
            usage.input_tokens,
            usage.output_tokens,
            usage.cache_read_tokens,
            usage.cache_write_tokens,
            usage.estimated_cost_usd,
            getattr(response, "stop_reason", None),
        )

        if getattr(response, "stop_reason", None) == "refusal":
            logger.warning("Claude refused (%s); caller should fall back", purpose)
            return ""
        return _extract_text(response)
