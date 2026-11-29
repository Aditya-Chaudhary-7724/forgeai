"""Regression: the weather tool must report the agent's own location, not a same-named town elsewhere.

Bug 25 (found by manual testing on the hosted app): demo-garden was asked "What's the weather at the
gardens right now?", called weather({'location': 'Greenfield'}) (the organisation's name) and got
"Greenfield, United States", while the brief puts the gardens in Leeds, UK.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
import requests

from forgeai.generator.location import LocationOut, check_location, extract_default_location
from forgeai.generator.generator import generate_agent
from forgeai.intake.interviewer import build_requirements
from forgeai.intake.profiler import profile_corpus
from forgeai.llm import build_client
from forgeai.runner.agent import AgentRuntime, load_definition
from forgeai.schemas import Location, Requirements, ToolConfig, WeatherToolConfig
from forgeai.tools.base import ToolContext, ToolError
from forgeai.tools.registry import REGISTRY
from forgeai.tools.weather import (FORECAST_URL, GEOCODE_URL, UNKNOWN_CONDITIONS, WMO_CODES, country_matches,
                                   describe_code, is_vague)

REPO = Path(__file__).resolve().parent.parent
GARDEN = next((REPO / "runs" / "fast_profile_7b").glob("*greenfield*"))
LEEDS = Location(city="Leeds", country="United Kingdom", country_code="GB")
GARDENS = LEEDS.model_copy(update={"site": "the gardens"})
AGENT = "Greenfield Community Gardens Assistant"

# A fake geocoder: US towns rank first for bare names, as the real open-meteo search does for "Greenfield".
PLACES = {
    "greenfield": [
        {"name": "Greenfield", "admin1": "Indiana", "country": "United States", "country_code": "US",
         "latitude": 39.78, "longitude": -85.77},
        {"name": "Greenfield", "admin1": "England", "country": "United Kingdom", "country_code": "GB",
         "latitude": 53.53, "longitude": -2.01},
    ],
    "leeds": [
        {"name": "Leeds", "admin1": "Alabama", "country": "United States", "country_code": "US",
         "latitude": 33.55, "longitude": -86.54},
        {"name": "Leeds", "admin1": "England", "country": "United Kingdom", "country_code": "GB",
         "latitude": 53.80, "longitude": -1.55},
    ],
    "paris": [{"name": "Paris", "admin1": "Île-de-France", "country": "France", "country_code": "FR",
               "latitude": 48.85, "longitude": 2.35}],
}


WEATHER_CODE = [3]  # what the fake forecast returns; tests may change it


class _Resp:
    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict[str, Any]:
        return self.data


@pytest.fixture
def geocoder(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []

    def fake_get(url: str, params: dict[str, Any], timeout: float) -> _Resp:
        assert timeout
        calls.append({"url": url, **params})
        if url == GEOCODE_URL:
            hits = PLACES.get(params["name"].casefold(), [])
            if "countryCode" in params:
                hits = [h for h in hits if h["country_code"] == params["countryCode"]]
            return _Resp({"results": hits[: params["count"]]})
        assert url == FORECAST_URL
        return _Resp({"current": {"temperature_2m": round(params["latitude"] / 5, 1), "relative_humidity_2m": 80,
                                  "wind_speed_10m": 12, "weather_code": WEATHER_CODE[0], "time": "2026-11-29T10:00"}})

    monkeypatch.setattr(requests, "get", fake_get)
    return calls


def _run(location: str, default: Location | None, agent_name: str = AGENT) -> dict[str, Any]:
    ctx = ToolContext(docs_dir=Path("."), tool_config=ToolConfig(weather=WeatherToolConfig(default_location=default)),
                      agent_name=agent_name)
    return REGISTRY["weather"].run({"location": location}, ctx)


def test_site_name_uses_default_location(geocoder) -> None:
    # bug 25: the model passed the organisation's name, which a bare geocode puts in the US
    for site in ("Greenfield", "Greenfield, United Kingdom", "Greenfield Community Gardens"):
        out = _run(site, GARDENS)
        assert out["location"] == "Leeds, England, United Kingdom", site  # resolved name, for the answer to state
        assert out["requested_location"] == site and "location_fallback" not in out
    geo = [c for c in geocoder if c["url"] == GEOCODE_URL]
    assert all(c.get("countryCode") == "GB" for c in geo)  # the country is always part of geocoding


def test_unknown_name_falls_back_to_default_with_warning(geocoder, caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="forgeai.tools.weather"):
        out = _run("Plot Seventeen", GARDENS)
    assert out["location"].startswith("Leeds, England") and out["location_fallback"]
    assert any("Plot Seventeen" in r.getMessage() for r in caplog.records)


def test_vague_location_uses_default_without_warning(geocoder) -> None:
    for vague in ("here", "the site", "", "near me", "the gardens", "our depot"):
        assert is_vague(vague), vague
    assert not is_vague("The Hague") and not is_vague("Paris")
    for loc in ("here", "the gardens"):
        out = _run(loc, GARDENS)
        assert out["location"] == "Leeds, England, United Kingdom" and "location_fallback" not in out


def test_matching_request_is_kept(geocoder) -> None:
    for loc in ("Leeds", "Leeds, UK", "Leeds, United Kingdom", "leeds, england"):
        out = _run(loc, LEEDS)
        assert out["location"] == "Leeds, England, United Kingdom" and "location_fallback" not in out, loc


def test_explicit_other_place_returns_out_of_area_message(geocoder, caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="forgeai.tools.weather"):
        for loc in ("Paris", "Paris, France", "Leeds, United States"):
            out = _run(loc, GARDENS)
            assert out["out_of_area"] is True and "temperature_c" not in out, loc  # never another place's weather
            assert out["message"] == "I can only report weather for the gardens in Leeds, United Kingdom."
            assert out["available_location"] == "Leeds, United Kingdom"
    assert any("outside the agent's area" in r.getMessage() for r in caplog.records)
    # the wording comes from default_location, not from code
    depot = Location(city="Leeds", country="United Kingdom", country_code="GB", site="the depot")
    assert _run("Paris", depot, agent_name="Depot Helper")["message"] == (
        "I can only report weather for the depot in Leeds, United Kingdom.")
    assert _run("Paris", LEEDS)["message"] == "I can only report weather for Leeds, United Kingdom."


def test_weather_codes_are_described(geocoder) -> None:
    assert describe_code(0) == "clear sky" and describe_code(3) == "overcast" and describe_code(61) == "light rain"
    assert describe_code(999) == UNKNOWN_CONDITIONS == "unknown conditions"
    assert describe_code(None) == describe_code("x") == UNKNOWN_CONDITIONS
    assert len(WMO_CODES) == 28  # every code open-meteo documents
    for code, want in ((0, "clear sky"), (61, "light rain"), (42, "unknown conditions")):
        WEATHER_CODE[0] = code
        out = _run("here", GARDENS)
        assert out["conditions"] == want and out["weather_code"] == code
    WEATHER_CODE[0] = 3


def test_without_default_country_in_argument_is_honoured(geocoder) -> None:
    assert _run("Leeds, United Kingdom", None)["location"] == "Leeds, England, United Kingdom"
    assert _run("Greenfield", None)["location"] == "Greenfield, Indiana, United States"  # old behaviour, no default
    with pytest.raises(ToolError, match="not found"):
        _run("Paris, Germany", None)


def test_country_matching_accepts_codes_names_initials_and_regions() -> None:
    gb = PLACES["leeds"][1]
    assert country_matches(gb, "United Kingdom") and country_matches(gb, "UK") and country_matches(gb, "England")
    assert country_matches(gb, "", "gb") and not country_matches(gb, "United States")
    assert not country_matches(PLACES["leeds"][0], "UK")


# ------------------------------------------------------------ generation-time extraction
def _req(scope: str = "Answers member questions.") -> Requirements:
    return Requirements(scope=scope, agent_name="garden-helper")


def test_extraction_keeps_city_only_if_it_is_in_the_text() -> None:
    src = "It should tell members the current weather at the gardens in Leeds."
    ok, _ = check_location(LocationOut(city="Leeds", country="United Kingdom", country_code="gb", site="",
                                       evidence="in Leeds"), src)
    assert ok == LEEDS  # country inferred by the model is allowed; code normalised
    site, _ = check_location(LocationOut(city="Leeds", country="United Kingdom", country_code="GB",
                                         site="The Gardens", evidence=""), src)
    assert site == GARDENS
    long_site, _ = check_location(LocationOut(city="Leeds", country="United Kingdom", country_code="GB",
                                              site="Greenfield Community Gardens CIC", evidence=""), src)
    assert long_site.site == ""  # only a short "the <noun>" phrase is used in messages
    lie, note = check_location(LocationOut(city="Manchester", country="United Kingdom", country_code="GB",
                                           site="", evidence=""), src)
    assert lie is None and "does not appear" in note
    none, _ = check_location(LocationOut(city="", country="", country_code="", site="", evidence=""), src)
    assert none is None
    bad_code, _ = check_location(LocationOut(city="Leeds", country="United Kingdom", country_code="GBR",
                                             site="", evidence=""), src)
    assert bad_code is not None and bad_code.country_code == ""


def test_extraction_with_fake_llm() -> None:
    llm = build_client()
    loc, note = extract_default_location("Tell members the weather at our site in Leeds, United Kingdom.", _req(),
                                         [], llm)
    assert loc is not None and loc.label() == "Leeds, United Kingdom", note
    loc, _ = extract_default_location("A helper for staff questions.", _req(), [], llm)
    assert loc is None


def test_generated_definition_carries_default_location(docs_dir: Path) -> None:
    brief = ("Build an assistant for staff that answers policy questions and tells them the current weather "
             "at our depot in Leeds, United Kingdom.")
    llm = build_client()
    prof, docs = profile_corpus(docs_dir, llm)
    req = build_requirements(brief, prof, [], llm)
    defn, _, notes = generate_agent(req, prof, docs, llm, agent_id="a", brief=brief, model="m")
    assert "weather" in defn.tools
    home = defn.tool_config.weather.default_location
    assert home.label() == "Leeds, United Kingdom" and home.site == "the depot"
    assert "default location the depot in Leeds" in notes["location_note"]


# ------------------------------------------------------------ the committed demo agent
def test_committed_demo_garden_defaults_to_leeds(geocoder) -> None:
    defn = load_definition(GARDEN / "agent_definition.yaml")
    assert defn.tool_config.weather.default_location == GARDENS
    rt = AgentRuntime.from_path(GARDEN / "agent_definition.yaml")
    assert "Leeds, United Kingdom" in rt._tools_block()  # the model is shown the default, not a sample city
    out = REGISTRY["weather"].run({"location": "Greenfield"}, rt.tool_ctx)
    assert out["location"] == "Leeds, England, United Kingdom" and out["conditions"] == "overcast"


def test_demo_garden_chat_end_to_end(geocoder) -> None:
    """Fake LLM + fake geocoder through the real runner: site question names Leeds, Paris gets the message."""
    rt = AgentRuntime.from_path(GARDEN / "agent_definition.yaml")
    r = rt.answer("What's the weather at the gardens right now?")
    call = r.tool_calls[0]
    assert call.tool == "weather" and call.args == {"location": "here"}
    assert call.result["location"] == "Leeds, England, United Kingdom"  # the fake's answer step may still refuse
    r = rt.answer("What's the weather in Paris?")
    assert r.tool_calls[0].result["out_of_area"]
    assert r.answer == "I can only report weather for the gardens in Leeds, United Kingdom."
    assert "Paris" not in r.answer and "°" not in r.answer


def test_answer_names_the_resolved_location() -> None:
    from forgeai.runner.agent import ToolCall

    call = ToolCall(tool="weather", args={"location": "Greenfield, United Kingdom"})
    call.result = {"location": "Leeds, England, United Kingdom", "requested_location": "Greenfield, United Kingdom"}
    notes: list[str] = []
    fixed = AgentRuntime._state_tool_locations("The weather at Greenfield, United Kingdom is 4.9°C.", [call], notes)
    assert fixed == "The weather at Leeds, England, United Kingdom is 4.9°C." and "corrected" in notes[0]
    fixed = AgentRuntime._state_tool_locations("It is 4.9°C and calm.", [call], notes)
    assert fixed.endswith("(Location: Leeds, England, United Kingdom.)")
    ok = "In Leeds it is 4.9°C."
    assert AgentRuntime._state_tool_locations(ok, [call], []) == ok
