"""Live weather from open-meteo (keyless). Strict timeouts; errors become tool errors."""

from __future__ import annotations

from typing import Any

import requests

from forgeai.tools.base import Tool, ToolContext, ToolError

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"


def _run(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    location = str(args["location"]).strip()[:100]
    timeout = ctx.settings.http_timeout
    try:
        g = requests.get(GEOCODE_URL, params={"name": location, "count": 1}, timeout=timeout)
        g.raise_for_status()
        results = g.json().get("results") or []
        if not results:
            raise ToolError(f"location '{location}' not found")
        place = results[0]
        f = requests.get(FORECAST_URL, timeout=timeout, params={
            "latitude": place["latitude"], "longitude": place["longitude"],
            "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
        })
        f.raise_for_status()
        cur = f.json().get("current", {})
    except requests.RequestException as exc:
        raise ToolError(f"weather service unavailable: {type(exc).__name__}") from exc
    return {"location": f"{place.get('name')}, {place.get('country', '')}".strip(", "),
            "temperature_c": cur.get("temperature_2m"), "humidity_pct": cur.get("relative_humidity_2m"),
            "wind_kmh": cur.get("wind_speed_10m"), "weather_code": cur.get("weather_code"),
            "observed_at": cur.get("time")}


TOOL = Tool(
    name="weather",
    description="Current live weather (temperature, wind, humidity) for a named city or port.",
    args_schema={"type": "object", "properties": {"location": {"type": "string"}},
                 "required": ["location"], "additionalProperties": False},
    capability_tags=("live_weather",),
    fn=_run,
    example_args={"location": "Rotterdam"},
)
