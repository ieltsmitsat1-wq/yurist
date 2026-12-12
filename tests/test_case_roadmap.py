"""«🧭 Mening ishim»: roadmap parsing, formatting and buttons."""

from unittest.mock import AsyncMock

from app.bot import menu_sections
from app.bot.handlers.public.case_roadmap import format_roadmap, roadmap_kb
from app.services.ai.case_roadmap import CaseRoadmap, CaseRoadmapService, parse_roadmap

COURT_TYPES = ["Fuqarolik ishlari bo'yicha sudlar", "Iqtisodiy sudlar"]


def test_parse_roadmap_keeps_known_court_and_caps_lists() -> None:
    raw = (
        '```json\n{"title": "Ish haqi", "steps": ["a","b","c","d","e","f","g"], '
        '"documents": ["Mehnat shartnomasi", " "], "deadline": "", '
        '"court_type": "Fuqarolik ishlari bo\'yicha sudlar", "draft_request": "Talabnoma"}\n```'
    )
    roadmap = parse_roadmap(raw, COURT_TYPES, "Mening ishim")
    assert roadmap.title == "Ish haqi"
    assert len(roadmap.steps) == 6
    assert roadmap.documents == ["Mehnat shartnomasi"]
    assert roadmap.court_type == COURT_TYPES[0]
    assert roadmap.draft_request == "Talabnoma"


def test_parse_roadmap_drops_invented_court_and_bad_json() -> None:
    roadmap = parse_roadmap('{"steps": ["a"], "court_type": "Oy sudi"}', COURT_TYPES, "Fallback")
    assert roadmap.court_type == ""
    assert roadmap.title == "Fallback"
    assert parse_roadmap("not json", COURT_TYPES, "F").steps == []


def test_format_roadmap_escapes_and_falls_back_on_deadline() -> None:
    roadmap = CaseRoadmap(title="<b>x</b>", steps=["1 < 2"], documents=["Pasport"])
    text = format_roadmap(roadmap, "uz")
    assert "&lt;b&gt;x&lt;/b&gt;" in text
    assert "1 &lt; 2" in text
    assert "Aniq muddatni huquqshunos bilan tekshiring." in text


def test_roadmap_kb_buttons() -> None:
    full = CaseRoadmap(title="t", steps=["s"], draft_request="Talabnoma")
    data = [b.callback_data for row in roadmap_kb(full, 1, "uz").inline_keyboard for b in row]
    assert data == ["case:draft", "case:court:1", "lreq:start"]
    bare = CaseRoadmap(title="t", steps=["s"])
    assert [b.callback_data for row in roadmap_kb(bare, None, "ru").inline_keyboard for b in row] == ["lreq:start"]


async def test_service_sends_context_and_court_types() -> None:
    llm = AsyncMock()
    llm.generate_plain.return_value = '{"title": "T", "steps": ["s"]}'
    roadmap = await CaseRoadmapService(llm=llm).build("muammo", "uz", COURT_TYPES, legal_context="MK 1-modda")
    prompt = llm.generate_plain.call_args.kwargs["prompt"]
    assert "<legal_context>\nMK 1-modda" in prompt
    assert "Iqtisodiy sudlar" in prompt
    assert roadmap.steps == ["s"]


def test_case_section_is_off_for_clients_by_default() -> None:
    menu_sections.apply_snapshot({}, set())
    assert menu_sections.is_open_to_clients("case") is False
    assert menu_sections.section_for_text("/ishim").key == "case"  # type: ignore[union-attr]
