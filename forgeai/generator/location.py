"""Default location for the weather tool, extracted from the brief/requirements/docs at generation time.

LLM extracts; deterministic checks decide: the city must literally appear in the source text (so an invented
place is dropped), the country must be non-empty, and the country code must look like ISO 3166-1 alpha-2.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from forgeai.llm import LLMClient, LLMError
from forgeai.rag.loaders import LoadedDoc
from forgeai.schemas import Location, Requirements

MAX_EXCERPT_CHARS = 4000


class LocationOut(BaseModel):  # LLM-facing: no defaults
    city: str
    country: str
    country_code: str
    site: str
    evidence: str


def _excerpts(docs: list[LoadedDoc]) -> str:
    out, used = [], 0
    for d in docs:
        if d.table is not None:
            continue
        piece = f"[{d.file}] {d.text[:1200]}"
        if used + len(piece) > MAX_EXCERPT_CHARS:
            break
        out.append(piece)
        used += len(piece)
    return "\n\n".join(out) or "(none)"


def check_location(out: LocationOut, source_text: str) -> tuple[Location | None, str]:
    """Deterministic acceptance of the LLM's answer. Returns (location or None, note)."""
    city, country = out.city.strip(), out.country.strip()
    if not city:
        return None, "no home location named in the brief/docs"
    if not re.search(r"(?<!\w)" + re.escape(city) + r"(?!\w)", source_text, re.I):
        return None, f"rejected location {city!r}: the city does not appear in the brief, requirements or docs"
    if not country:
        return None, f"rejected location {city!r}: no country"
    code = out.country_code.strip().upper()
    if not re.fullmatch(r"[A-Z]{2}", code):
        code = ""
    site = out.site.strip()
    if len(site.split()) > 5 or not re.match(r"^(the|our|my) ", site, re.I):
        site = ""  # only a short "the <noun>" phrase is safe to put in user-facing messages
    loc = Location(city=city, country=country, country_code=code, site=site.lower())
    return loc, f"default location {loc.described()} ({code or 'no code'}); evidence {out.evidence!r}"


def extract_default_location(brief: str, req: Requirements, docs: list[LoadedDoc],
                             llm: LLMClient) -> tuple[Location | None, str]:
    req_text = "\n".join([req.scope, req.audience, *req.must_answer_topics, *req.assumptions,
                          *(c.answer for c in req.clarifications)])
    excerpts = _excerpts(docs)
    try:
        out = llm.json("generator/location", LocationOut, max_tokens=200, brief=brief, requirements=req_text,
                       doc_excerpts=excerpts)
    except LLMError as exc:
        return None, f"location LLM failed ({exc}); no default location"
    return check_location(out, "\n".join([brief, req_text, excerpts]))
