"""Live weather from open-meteo (keyless). Strict timeouts; errors become tool errors.

Location handling (the model is not trusted to name the right place):
- the agent definition may carry ``tool_config.weather.default_location`` (city + country, extracted from the
  brief at generation time);
- a vague request ("here", "on site", empty) uses the default location directly;
- geocoding always filters by country (from the default location, or from a "City, Country" argument), so a
  bare name never silently resolves to a same-named town on another continent;
- deterministic check: if the place a request resolves to is not the default location's city/country, the
  default location is used instead, a warning is logged and ``location_fallback`` is set in the result;
- the result's ``location`` is the place actually used, so the answer can state it.
"""

from __future__ import annotations

import logging
import re
from typing import Any

import requests

from forgeai.schemas.agent import Location
from forgeai.tools.base import Tool, ToolContext, ToolError

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_CANDIDATES = 10

log = logging.getLogger(__name__)

# Deictic / placeholder phrases that do not name a place at all.
_VAGUE = re.compile(r"^(?:(?:the |our |my |your |this |current |local )?(?:here|there|site|location|area|place|"
                    r"premises|venue|office|local|nearby|on site|onsite)|(?:right )?here|near me|local area)$", re.I)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.casefold()).strip()


def _initials(s: str) -> str:
    return "".join(w[0] for w in _norm(s).split())


def country_matches(place: dict[str, Any], country: str, country_code: str = "") -> bool:
    """Does a geocoder result lie in the given country? Accepts ISO code, full name, initials ("UK") or region."""
    if country_code and str(place.get("country_code", "")).upper() == country_code.upper():
        return True
    want = _norm(country)
    if not want:
        return False
    names = [_norm(str(place.get(k, ""))) for k in ("country", "admin1")]
    if want in names:
        return True
    # "UK" / "US"-style abbreviations of the result's country name
    return want.replace(" ", "") in (_initials(str(place.get("country", ""))), _norm(str(place.get("country_code", ""))))


def is_vague(location: str) -> bool:
    return not location.strip() or bool(_VAGUE.match(location.strip()))


def split_place(location: str) -> tuple[str, str]:
    """'Leeds, United Kingdom' -> ('Leeds', 'United Kingdom'); 'Leeds' -> ('Leeds', '')."""
    parts = [p.strip() for p in location.split(",") if p.strip()]
    if len(parts) >= 2:
        return parts[0], parts[-1]
    return (parts[0] if parts else ""), ""


def geocode(name: str, country: str, country_code: str, timeout: float) -> dict[str, Any] | None:
    """First geocoder result for ``name`` inside the country (or the first result if no country is known)."""
    params: dict[str, Any] = {"name": name, "count": GEOCODE_CANDIDATES}
    if country_code:
        params["countryCode"] = country_code.upper()
    g = requests.get(GEOCODE_URL, params=params, timeout=timeout)
    g.raise_for_status()
    results = g.json().get("results") or []
    if country or country_code:
        results = [r for r in results if country_matches(r, country, country_code)]
    return results[0] if results else None


def place_label(place: dict[str, Any]) -> str:
    parts = [str(place.get(k) or "") for k in ("name", "admin1", "country")]
    out: list[str] = []
    for p in parts:
        if p and p not in out:
            out.append(p)
    return ", ".join(out)


def _matches_default(place: dict[str, Any], default: Location) -> bool:
    return (_norm(str(place.get("name", ""))) == _norm(default.city)
            and country_matches(place, default.country, default.country_code))


def resolve(location: str, default: Location | None, timeout: float) -> tuple[dict[str, Any], str | None]:
    """Pick the place to report on. Returns (geocoder result, warning or None)."""
    if default is not None:
        warning = None
        if not is_vague(location):  # a vague request just uses the default, no warning
            name, country = split_place(location)
            same_country = not country or country_matches(
                {"country": default.country, "country_code": default.country_code}, country)
            code = default.country_code if same_country else ""
            place = geocode(name, country or default.country, code, timeout)
            if place is not None and _matches_default(place, default):
                return place, None
            got = place_label(place) if place else "no match"
            warning = (f"requested location '{location}' resolved to {got}, not the agent's default location "
                       f"{default.label()}; used the default location instead")
            log.warning("weather: %s", warning)
        place = geocode(default.city, default.country, default.country_code, timeout)
        if place is None:
            raise ToolError(f"default location '{default.label()}' not found by the geocoder")
        return place, warning
    name, country = split_place(location)
    if not name:
        raise ToolError("missing location; pass 'City, Country'")
    place = geocode(name, country, "", timeout)
    if place is None:
        raise ToolError(f"location '{location}' not found" + ("" if country else "; pass 'City, Country'"))
    return place, None


def _run(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    location = str(args.get("location") or "").strip()[:100]
    default = ctx.tool_config.weather.default_location if ctx.tool_config else None
    timeout = ctx.settings.http_timeout
    try:
        place, warning = resolve(location, default, timeout)
        f = requests.get(FORECAST_URL, timeout=timeout, params={
            "latitude": place["latitude"], "longitude": place["longitude"],
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
        })
        f.raise_for_status()
        cur = f.json().get("current", {})
    except requests.RequestException as exc:
        raise ToolError(f"weather service unavailable: {type(exc).__name__}") from exc
    out: dict[str, Any] = {
        "location": place_label(place), "requested_location": location,
        "temperature_c": cur.get("temperature_2m"), "humidity_pct": cur.get("relative_humidity_2m"),
        "wind_kmh": cur.get("wind_speed_10m"), "weather_code": cur.get("weather_code"),
        "observed_at": cur.get("time"),
    }
    if warning:
        # The details (incl. the rejected place) go to the log only: models echo any place named in the result.
        # Not called "warning" either: models read that as a weather warning.
        out["location_fallback"] = f"the requested place is not this agent's location; reporting {out['location']}"
    return out


TOOL = Tool(
    name="weather",
    description="Current live weather (temperature, wind, humidity) for a place given as 'City, Country'. "
                "The result's 'location' is the place actually used.",
    args_schema={"type": "object", "properties": {"location": {"type": "string"}},
                 "required": ["location"], "additionalProperties": False},
    capability_tags=("live_weather",),
    fn=_run,
    example_args={"location": "Rotterdam, Netherlands"},
)
