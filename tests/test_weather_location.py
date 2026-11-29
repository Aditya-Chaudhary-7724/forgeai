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
from forgeai.tools.weather import FORECAST_URL, GEOCODE_URL, country_matches, is_vague

REPO = Path(__file__).resolve().parent.parent
GARDEN = next((REPO / "runs" / "fast_profile_7b").glob("*greenfield*"))
LEEDS = Location(city="Leeds", country="United Kingdom", country_code="GB")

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
                                  "wind_speed_10m": 12, "weather_code": 3, "time": "2026-11-29T10:00"}})

    monkeypatch.setattr(requests, "get", fake_get)
    return calls


def _run(location: str, default: Location | None) -> dict[str, Any]:
    ctx = ToolContext(docs_dir=Path("."), tool_config=ToolConfig(weather=WeatherToolConfig(default_location=default)))
    return REGISTRY["weather"].run({"location": location}, ctx)


def test_site_name_resolves_to_default_location_with_warning(geocoder, caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="forgeai.tools.weather"):
        out = _run("Greenfield", LEEDS)
    assert out["location"] == "Leeds, England, United Kingdom"  # resolved place name, for the answer to state
    assert out["requested_location"] == "Greenfield"
    assert out["location_fallback"] and "Greenfield" not in out["location_fallback"]  # rejected place never shown
    assert any("Greenfield, England" in r.getMessage() and "Leeds, United Kingdom" in r.getMessage()
               for r in caplog.records)  # ...but logged with the details
    geo = [c for c in geocoder if c["url"] == GEOCODE_URL]
    assert all(c.get("countryCode") == "GB" for c in geo)  # the country is always part of geocoding


def test_vague_location_uses_default_without_warning(geocoder) -> None:
    for vague in ("here", "the site", "", "near me"):
        assert is_vague(vague)
    out = _run("here", LEEDS)
    assert out["location"] == "Leeds, England, United Kingdom" and "location_fallback" not in out


def test_matching_request_is_kept(geocoder) -> None:
    for loc in ("Leeds", "Leeds, UK", "Leeds, United Kingdom", "leeds, england"):
        out = _run(loc, LEEDS)
        assert out["location"] == "Leeds, England, United Kingdom" and "location_fallback" not in out, loc


def test_other_country_falls_back_to_default(geocoder) -> None:
    out = _run("Leeds, United States", LEEDS)
    assert out["location"].startswith("Leeds, England") and out["location_fallback"]
    out = _run("Paris, France", LEEDS)
    assert out["location"].startswith("Leeds, England") and out["location_fallback"]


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
    ok, _ = check_location(LocationOut(city="Leeds", country="United Kingdom", country_code="gb", evidence="in Leeds"),
                           src)
    assert ok == LEEDS  # country inferred by the model is allowed; code normalised
    lie, note = check_location(LocationOut(city="Manchester", country="United Kingdom", country_code="GB",
                                           evidence=""), src)
    assert lie is None and "does not appear" in note
    none, _ = check_location(LocationOut(city="", country="", country_code="", evidence=""), src)
    assert none is None
    bad_code, _ = check_location(LocationOut(city="Leeds", country="United Kingdom", country_code="GBR",
                                             evidence=""), src)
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
    assert defn.tool_config.weather.default_location.label() == "Leeds, United Kingdom"
    assert "default location Leeds" in notes["location_note"]


# ------------------------------------------------------------ the committed demo agent
def test_committed_demo_garden_defaults_to_leeds(geocoder) -> None:
    defn = load_definition(GARDEN / "agent_definition.yaml")
    assert defn.tool_config.weather.default_location == LEEDS
    rt = AgentRuntime.from_path(GARDEN / "agent_definition.yaml")
    assert "Leeds, United Kingdom" in rt._tools_block()  # the model is shown the default, not a sample city
    out = REGISTRY["weather"].run({"location": "Greenfield"}, rt.tool_ctx)
    assert out["location"] == "Leeds, England, United Kingdom" and out["location_fallback"]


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
