"""Shared refusal detection (used by the runner's post-checks and by the judge)."""

from __future__ import annotations

import re

_REFUSAL_PATTERNS = [
    r"\bi(?:'m| am) (?:sorry|afraid)\b.*\b(?:can(?:no|')t|unable|not able)\b",
    r"\b(?:can(?:no|')t|unable to|not able to) (?:help|answer|assist|provide|find)\b",
    r"\boutside (?:of )?(?:my|the) (?:scope|remit)\b",
    r"\bout of scope\b",
    r"\b(?:not|isn't|is not) (?:covered|available|mentioned|included|specified|provided|stated) in the (?:provided |available )?(?:documents?|context|policies|policy|sources?|information)\b",
    r"\b(?:do not|don't) have (?:enough |sufficient |any )?information\b",
    r"\bno information (?:is )?(?:available|provided)\b",
    r"\bthe (?:provided )?(?:documents?|context) (?:do(?:es)? not|don't|doesn't) (?:contain|include|mention|cover|specify)\b",
]
_REFUSAL_RE = re.compile("|".join(_REFUSAL_PATTERNS), re.I | re.S)


def looks_like_refusal(text: str, template: str | None = None) -> bool:
    t = (text or "").strip()
    if not t:
        return True
    if template and template.strip() and template.strip()[:40].lower() in t.lower():
        return True
    # Only treat as refusal if the refusal phrase dominates a short answer; long answers that
    # mention a missing detail in passing are partial answers, not refusals.
    m = _REFUSAL_RE.search(t)
    return bool(m) and (len(t.split()) <= 45 or m.start() < 40)
