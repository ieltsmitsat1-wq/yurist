"""Tests for the Gemini/Claude hybrid routing used by Instagram DMs."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import settings
from app.services.ai.claude_client import ClaudeClient, ClaudeUsage
from app.services.ai.complexity_router import ComplexityRouter, heuristic_complexity
from app.services.ai.llm_client import LLMService

COMPLEX_TEXT = (
    "Assalomu alaykum, 2024 yil martda qo'shnimga 15 million so'm qarz berdim, tilxat bor, "
    "lekin u qaytarmayapti va endi uyini sotmoqchi. Sudga da'vo bersam bo'ladimi?"
)


def _fake_response(text: str, stop_reason: str = "end_turn") -> Any:
    return SimpleNamespace(
        model="claude-sonnet-5-5",
        stop_reason=stop_reason,
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(
            input_tokens=1000,
            output_tokens=200,
            cache_read_input_tokens=0,
            cache_creation_input_tokens=0,
        ),
    )


def _fake_anthropic(response: Any) -> Any:
    create = AsyncMock(return_value=response)
    return SimpleNamespace(
        beta=SimpleNamespace(messages=SimpleNamespace(create=create)),
        messages=SimpleNamespace(create=create),
    ), create


def test_heuristic_short_message_is_simple() -> None:
    assert heuristic_complexity("Narxi qancha?") == "simple"


def test_heuristic_detailed_case_is_complex() -> None:
    assert heuristic_complexity(COMPLEX_TEXT) == "complex"


def test_usage_cost_estimate() -> None:
    usage = ClaudeUsage("claude-sonnet-5-5", 1_000_000, 100_000, 0, 0)
    assert usage.estimated_cost_usd == pytest.approx(3.0)


@pytest.mark.asyncio
async def test_claude_client_returns_text_and_uses_fallbacks() -> None:
    fake, create = _fake_anthropic(_fake_response("Javob"))
    text = await ClaudeClient(client=fake).generate(system="sys", prompt="savol")
    assert text == "Javob"
    kwargs = create.call_args.kwargs
    assert kwargs["fallbacks"] == "default"
    assert kwargs["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "temperature" not in kwargs


@pytest.mark.asyncio
async def test_claude_client_refusal_returns_empty() -> None:
    fake, _ = _fake_anthropic(_fake_response("", stop_reason="refusal"))
    assert await ClaudeClient(client=fake).generate(system="s", prompt="p") == ""


@pytest.mark.asyncio
async def test_router_skips_api_for_short_messages() -> None:
    claude = SimpleNamespace(generate=AsyncMock())
    assert await ComplexityRouter(claude=claude).classify("Salom") == "simple"
    claude.generate.assert_not_called()


@pytest.mark.asyncio
async def test_router_uses_claude_answer() -> None:
    claude = SimpleNamespace(generate=AsyncMock(return_value="COMPLEX"))
    with patch.object(settings, "ANTHROPIC_API_KEY", "test-key"):
        result = await ComplexityRouter(claude=claude).classify(COMPLEX_TEXT)
    assert result == "complex"
    assert claude.generate.call_args.kwargs["model"] == settings.CLAUDE_ROUTER_MODEL


@pytest.mark.asyncio
async def test_router_falls_back_to_heuristic_on_error() -> None:
    claude = SimpleNamespace(generate=AsyncMock(side_effect=RuntimeError("down")))
    with patch.object(settings, "ANTHROPIC_API_KEY", "test-key"):
        assert await ComplexityRouter(claude=claude).classify(COMPLEX_TEXT) == "complex"


@pytest.mark.asyncio
async def test_router_without_key_uses_heuristic() -> None:
    claude = SimpleNamespace(generate=AsyncMock())
    with patch.object(settings, "ANTHROPIC_API_KEY", ""):
        assert await ComplexityRouter(claude=claude).classify(COMPLEX_TEXT) == "complex"
    claude.generate.assert_not_called()


@pytest.mark.asyncio
async def test_llm_uses_claude_for_complex() -> None:
    claude = SimpleNamespace(generate=AsyncMock(return_value="Claude javobi"))
    service = LLMService(client=SimpleNamespace(), claude=claude)
    with patch.object(service, "_generate_with_gemini", AsyncMock(return_value="Gemini")) as gem:
        text = await service._generate_text("p", "s", use_claude=True)
    assert text == "Claude javobi"
    gem.assert_not_called()


@pytest.mark.asyncio
async def test_llm_falls_back_to_gemini_when_claude_fails() -> None:
    claude = SimpleNamespace(generate=AsyncMock(side_effect=RuntimeError("500")))
    service = LLMService(client=SimpleNamespace(), claude=claude)
    with patch.object(service, "_generate_with_gemini", AsyncMock(return_value="Gemini")):
        assert await service._generate_text("p", "s", use_claude=True) == "Gemini"


@pytest.mark.asyncio
async def test_llm_simple_question_stays_on_gemini() -> None:
    claude = SimpleNamespace(generate=AsyncMock())
    service = LLMService(client=SimpleNamespace(), claude=claude)
    with patch.object(service, "_generate_with_gemini", AsyncMock(return_value="Gemini")):
        assert await service._generate_text("p", "s") == "Gemini"
    claude.generate.assert_not_called()
