"""The tool registry (exactly four tools) and capability canonicalisation."""

from __future__ import annotations

import re

from forgeai.tools import calculator, csv_lookup, current_date, weather
from forgeai.tools.base import Tool

REGISTRY: dict[str, Tool] = {t.name: t for t in (csv_lookup.TOOL, calculator.TOOL, weather.TOOL, current_date.TOOL)}

# Free-text capability phrases (from the LLM) -> canonical capability tags.
# Each entry is a regex matched at a word boundary (so "sum" never matches "summary").
CAPABILITY_SYNONYMS: dict[str, tuple[str, ...]] = {
    "tabular_lookup": (r"tabular", r"tables?\b", r"csv", r"look ?ups?\b", r"look up", r"catalogu?e?s?\b",
                       r"spreadsheet", r"inventory", r"structured data", r"rows?\b"),
    "numeric_calculation": (r"calculat", r"arithmetic", r"numeric", r"math", r"compute", r"sum\b", r"sums\b",
                            r"totals?\b", r"multipl", r"percentages?\b", r"cost estimat"),
    "live_weather": (r"weather", r"forecast", r"temperature", r"wind\b", r"meteo"),
    "date_awareness": (r"dates?\b", r"today", r"calendar", r"deadlines?\b", r"time[- ]aware", r"current time",
                       r"day of (the )?week"),
}


def canonical_capabilities(phrases: list[str]) -> list[str]:
    out: list[str] = []
    for p in phrases:
        low = p.lower()
        for tag, keys in CAPABILITY_SYNONYMS.items():
            if any(re.search(r"\b" + k, low) for k in keys) and tag not in out:
                out.append(tag)
    return out


def get_tool(name: str) -> Tool:
    if name not in REGISTRY:
        raise KeyError(f"unknown tool '{name}'")
    return REGISTRY[name]


def tool_specs(names: list[str]) -> list[dict]:
    return [REGISTRY[n].spec() for n in names if n in REGISTRY]
