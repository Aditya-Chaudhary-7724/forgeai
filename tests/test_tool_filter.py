"""The deterministic tool filter: an HR agent with a weather tool is a defect."""

import pytest

from forgeai.generator.tool_filter import decide_tools
from forgeai.schemas import Clarification, CorpusProfile, DocProfile, Requirements
from forgeai.tools.registry import canonical_capabilities

HR_BRIEF = ("Build an assistant that answers shore staff questions about annual leave, sick leave, travel and "
            "expense claims and the code of conduct, using our HR policy PDFs.")


def _profile(csv: bool = False) -> CorpusProfile:
    docs = [DocProfile(file="leave.pdf", doc_type="pdf", size_bytes=1, n_words=900)]
    if csv:
        docs.append(DocProfile(file="spares.csv", doc_type="csv", size_bytes=1, n_rows=150, n_words=3000,
                               columns=["part_no", "unit_price"], numeric_columns=["unit_price"]))
    return CorpusProfile(docs_dir="d", docs=docs, total_words=900, tabular_fraction=0.0, kind="prose")


def test_hr_agent_never_gets_weather_even_if_llm_insists() -> None:
    # the small model over-claims: capability list AND tool proposal both include weather
    req = Requirements(scope="HR policy assistant", required_capabilities=["live weather", "numeric calculation"])
    req.canonical_capabilities = canonical_capabilities(req.required_capabilities)
    sel = decide_tools(req, HR_BRIEF, _profile(), llm_proposed=["weather", "calculator", "csv_lookup"])
    assert "weather" not in sel.accepted
    assert sel.accepted == []
    weather = next(d for d in sel.decisions if d.tool == "weather")
    assert weather.proposed_by_llm and not weather.accepted and "no supporting evidence" in weather.reason
    csv = next(d for d in sel.decisions if d.tool == "csv_lookup")
    assert "no CSV" in csv.reason


def test_procurement_agent_gets_csv_and_calculator() -> None:
    brief = "Procurement assistant over our spares catalogue: look up parts and calculate order totals and costs."
    req = Requirements(scope="spares", required_capabilities=["tabular lookup", "numeric calculation"])
    req.canonical_capabilities = canonical_capabilities(req.required_capabilities)
    sel = decide_tools(req, brief, _profile(csv=True), llm_proposed=["csv_lookup"])
    assert sorted(sel.accepted) == ["calculator", "csv_lookup"]
    calc = next(d for d in sel.decisions if d.tool == "calculator")
    assert not calc.proposed_by_llm and calc.accepted  # deterministic filter decides, not the LLM


def test_weather_accepted_only_with_brief_evidence() -> None:
    req = Requirements(scope="port ops", required_capabilities=["live weather"])
    req.canonical_capabilities = canonical_capabilities(req.required_capabilities)
    sel = decide_tools(req, "Help port captains with berth rules and the current weather forecast.", _profile(), [])
    assert "weather" in sel.accepted


def test_llm_default_answers_are_not_evidence_but_human_answers_are() -> None:
    def req_with(source: str) -> Requirements:
        r = Requirements(scope="x", required_capabilities=["date awareness"],
                         clarifications=[Clarification(question="q", answer="Yes, it should know today's date",
                                                       source=source)])  # type: ignore[arg-type]
        r.canonical_capabilities = canonical_capabilities(r.required_capabilities)
        return r

    # unattended default = written by the LLM itself -> not independent evidence (spares demo bug)
    sel = decide_tools(req_with("default"), "Policy assistant.", _profile(), ["current_date", "web_search"])
    assert "current_date" not in sel.accepted
    assert any(d.tool == "web_search" and not d.accepted for d in sel.decisions)
    # the same sentence typed by a human in the interview does count
    assert "current_date" in decide_tools(req_with("user"), "Policy assistant.", _profile(), []).accepted


def test_policy_deadlines_do_not_imply_date_tool() -> None:
    req = Requirements(scope="x", required_capabilities=["date awareness"])
    req.canonical_capabilities = canonical_capabilities(req.required_capabilities)
    sel = decide_tools(req, "Answer questions about expense claim deadlines and notice periods.", _profile(), [])
    assert "current_date" not in sel.accepted


def test_mentioning_a_percentage_is_not_a_calculation_request() -> None:
    req = Requirements(scope="hr", required_capabilities=["numeric calculation"])
    req.canonical_capabilities = canonical_capabilities(req.required_capabilities)
    hr = "Staff ask what the salary band and annual bonus percentage is for each grade, and hotel prices."
    assert "calculator" not in decide_tools(req, hr, _profile(), ["calculator"]).accepted
    spares = "Look up parts and calculate order totals for a given quantity."
    assert "calculator" in decide_tools(req, spares, _profile(csv=True), []).accepted


# ---- audit: three extra synthetic briefs, worst case = the LLM claims every capability and proposes every tool
OVERCLAIM = ["tabular lookup", "numeric calculation", "date awareness", "live weather"]
ALL_TOOLS = ["csv_lookup", "calculator", "weather", "current_date"]


def _overclaiming_req() -> Requirements:
    r = Requirements(scope="x", required_capabilities=OVERCLAIM)
    r.canonical_capabilities = canonical_capabilities(r.required_capabilities)
    return r


@pytest.mark.parametrize("brief,csv,expected", [
    # zero tools: a pure document Q&A brief, no table, no arithmetic, no clock, no live data
    ("Build a visitor FAQ assistant for a city museum. Visitors ask about opening hours, ticket types, the "
     "photography rules, accessibility and the cloakroom. Keep answers brief and polite.", False, []),
    # needs current_date: questions are relative to today
    ("Help university students with the coursework regulations: late-submission penalties, extension requests "
     "and how many days are left until each assignment deadline relative to today.", False, ["current_date"]),
    # needs csv_lookup + calculator: table + explicit computation verb
    ("Assistant for the canteen manager: look up items in the supplier price list and work out the total cost of "
     "an order for a given number of portions.", True, ["calculator", "csv_lookup"]),
    # the community-garden brief (live weather explicitly requested)
    ("Members often check whether it is a good day for watering, so it should be able to tell them the current "
     "weather at the gardens in Leeds.", False, ["weather"]),
])
def test_synthetic_briefs_get_exactly_the_right_tools(brief: str, csv: bool, expected: list[str]) -> None:
    sel = decide_tools(_overclaiming_req(), brief, _profile(csv=csv), ALL_TOOLS)
    assert sorted(sel.accepted) == expected
    for d in sel.decisions:  # every rejection carries a reason
        assert d.reason
