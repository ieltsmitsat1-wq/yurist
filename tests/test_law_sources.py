"""Lex.uz sources under AI answers."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.bot.handlers.public import inquiry as inquiry_handlers
from app.services import group_service as gs
from app.services.ai import law_sources as ls
from app.services.ai.law_sources import LawSource
from app.services.ai.llm_client import LegalAnalysisResult
from app.services.ai.rag import RAGService
from app.services.inquiry_service import InquiryService


def _chunk(title: str, article: str | None, url: str | None) -> SimpleNamespace:
    return SimpleNamespace(law_title=title, article_number=article, lex_url=url, chunk_text="matn")


MEHNAT = LawSource("Mehnat kodeksi", "131-modda", "https://lex.uz/docs/6257288#6260123")
OILA = LawSource("Oila kodeksi", "99-modda", "https://lex.uz/docs/104720#105300")


def test_only_lex_uz_links_are_kept_once() -> None:
    chunks = [
        _chunk("Mehnat kodeksi", "131-modda", MEHNAT.url),
        _chunk("Mehnat kodeksi", "131-modda", MEHNAT.url),
        _chunk("Soxta", "1-modda", "https://lex.uz.evil.com/docs/1"),
        _chunk("Http", "2-modda", "http://lex.uz/docs/2"),
        _chunk("Script", "3-modda", 'https://lex.uz/docs/3"><script>'),
        _chunk("Bo'sh", "4-modda", None),
        _chunk("Www", None, "https://www.lex.uz/docs/5"),
    ]
    assert ls.sources_from_chunks(chunks) == [
        MEHNAT,
        LawSource("Www", "", "https://www.lex.uz/docs/5"),
    ]


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Mehnat kodeksining 131-moddasiga ko'ra ...", True),
        ("131 - modda bo'yicha", True),
        ("Согласно статье 131 Трудового кодекса", True),
        ("ст. 131 ТК", True),
        ("1131-modda", False),
        ("13-modda", False),
        ("Hech qaysi modda", False),
    ],
)
def test_is_cited(answer: str, expected: bool) -> None:
    assert ls.is_cited(answer, MEHNAT) is expected


def test_pick_prefers_cited_articles() -> None:
    assert ls.pick_sources("Oila kodeksi 99-moddasi", [MEHNAT, OILA]) == [OILA]


def test_pick_shows_all_when_none_cited_and_caps_count() -> None:
    many = [LawSource("Kodeks", f"{i}-modda", f"https://lex.uz/docs/{i}") for i in range(5)]
    assert ls.pick_sources("Umumiy javob", many) == many[: ls.MAX_SOURCES]
    assert ls.pick_sources("Javob", []) == []


def test_render_escapes_and_links() -> None:
    source = LawSource("Kodeks <b>", "5-modda", "https://lex.uz/docs/1?a=1&b=2")
    block = ls.render_html([source], "uz")
    assert block.startswith(ls.HEADING["uz"])
    assert '<a href="https://lex.uz/docs/1?a=1&amp;b=2">Kodeks &lt;b&gt;, 5-modda</a>' in block
    assert ls.render_plain([source], "ru").splitlines() == [
        ls.HEADING["ru"],
        "• Kodeks <b>, 5-modda: https://lex.uz/docs/1?a=1&b=2",
    ]
    assert ls.render_html([], "uz") == "" and ls.render_plain([], "uz") == ""


@pytest.mark.asyncio
async def test_rag_search_with_sources_uses_one_search() -> None:
    rag = RAGService(client=object())
    chunks = [_chunk("Mehnat kodeksi", "131-modda", MEHNAT.url)]
    rag.find_relevant_chunks = AsyncMock(return_value=chunks)  # type: ignore[method-assign]
    context, sources = await rag.search_with_sources("ish haqi", session=MagicMock())
    assert "Mehnat kodeksi (131-modda)" in context
    assert sources == [MEHNAT]
    rag.find_relevant_chunks.assert_awaited_once()


def _analysis(text: str, legal: bool = True) -> LegalAnalysisResult:
    return LegalAnalysisResult(text, "low", 10, "", "none", legal)


@pytest.mark.asyncio
async def test_inquiry_attaches_sources_only_for_legal_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services.chat_service import ChatService
    from app.services.org_settings_service import OrgSettingsService
    from app.services.user_service import UserService

    monkeypatch.setattr(ChatService, "get_recent_history_context", AsyncMock(return_value=""))
    monkeypatch.setattr(
        OrgSettingsService,
        "get_settings",
        AsyncMock(return_value=SimpleNamespace(contact_phone="1", working_hours="9-18")),
    )
    monkeypatch.setattr(UserService, "decrement_question", AsyncMock())
    monkeypatch.setattr(InquiryService, "get_approved_response_examples", AsyncMock(return_value=None))

    rag = MagicMock()
    rag.search_with_sources = AsyncMock(return_value=("ctx", [MEHNAT, OILA]))
    llm = MagicMock()
    service = InquiryService(llm_service=llm, rag_service=rag)
    user = SimpleNamespace(id=1, language="uz")
    session = MagicMock()
    session.commit = AsyncMock()
    session.refresh = AsyncMock()

    llm.analyze_legal_inquiry = AsyncMock(return_value=_analysis("Mehnat kodeksi 131-moddasi"))
    _inq, analysis = await service.process_text_inquiry(session, user, "Ish haqi berilmadi")  # type: ignore[arg-type]
    assert analysis.sources == [MEHNAT]

    llm.analyze_legal_inquiry = AsyncMock(return_value=_analysis("Salom!", legal=False))
    _inq, analysis = await service.process_text_inquiry(session, user, "Salom")  # type: ignore[arg-type]
    assert analysis.sources == []


@pytest.mark.asyncio
async def test_private_answer_carries_sources_block() -> None:
    message = MagicMock()
    message.answer = AsyncMock()
    await inquiry_handlers._send_safe_response(message, "**Javob**", "kb", sources=[MEHNAT], lang="uz")
    text = message.answer.await_args.args[0]
    assert text.startswith("<b>Javob</b>\n\n📚 Qonun manbalari:")
    assert f'<a href="{MEHNAT.url}">' in text
    assert message.answer.await_args.kwargs["reply_markup"] == "kb"


@pytest.mark.asyncio
async def test_private_answer_plain_fallback_keeps_links() -> None:
    message = MagicMock()
    message.answer = AsyncMock(side_effect=[Exception("bad html"), None])
    await inquiry_handlers._send_safe_response(message, "Javob <x", None, sources=[MEHNAT], lang="uz")
    plain = message.answer.await_args_list[1].args[0]
    assert plain.endswith(f"Mehnat kodeksi, 131-modda: {MEHNAT.url}")
    assert message.answer.await_args_list[1].kwargs["parse_mode"] is None


@pytest.mark.asyncio
async def test_long_private_answer_puts_sources_and_keyboard_last() -> None:
    message = MagicMock()
    message.answer = AsyncMock()
    long_text = "\n\n".join(["x" * 1900] * 3)
    await inquiry_handlers._send_safe_response(message, long_text, "kb", sources=[MEHNAT], lang="uz")
    calls = message.answer.await_args_list
    assert len(calls) >= 2
    assert all(len(c.args[0]) <= 3900 for c in calls)
    assert "📚 Qonun manbalari:" in calls[-1].args[0]
    assert calls[-1].kwargs["reply_markup"] == "kb"
    assert all(c.kwargs["reply_markup"] is None for c in calls[:-1])


@pytest.mark.asyncio
async def test_answer_without_sources_is_unchanged() -> None:
    message = MagicMock()
    message.answer = AsyncMock()
    await inquiry_handlers._send_safe_response(message, "Javob", None)
    assert message.answer.await_args.args[0] == "Javob"


def test_group_answer_keeps_sources_when_cut() -> None:
    footer = ls.render_html([MEHNAT], "uz")
    text = gs.format_answer("\n".join(["satr " * 50] * 40), footer)
    assert len(text) <= gs.ANSWER_MAX_CHARS
    assert text.endswith(footer)
    assert gs.format_answer("Qisqa") == "Qisqa"
