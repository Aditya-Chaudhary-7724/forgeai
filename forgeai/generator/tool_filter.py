"""Deterministic tool selection.

The LLM *proposes* tools; this filter *decides*. A tool is attached only if
(a) its capability tag is among the requirements' canonical capabilities AND
(b) independent evidence for it exists in the human-authored text (brief +
answers a human actually typed; NOT the LLM's unattended defaults) or in the documents themselves. The LLM's own
capability list is not enough on its own, because small models over-claim.
"""

from __future__ import annotations

import re

from forgeai.schemas import CorpusProfile, Requirements, ToolDecision, ToolSelection

# Evidence the *brief / clarifications* must contain for each tool.
INTENT_PATTERNS: dict[str, str] = {
    # computation verbs only: merely mentioning a price/percentage/discount is not a request to calculate
    "calculator": r"calculat|\bcompute|work(s|ing)? out|\btotals?\b|\bsum (of|up)\b|multipl|add(s|ing)? up|"
                  r"how much (would|will|does|do|is) .{0,40}(cost|come to|total)",
    "weather": r"weather|forecast|temperature|\bwind\b|\bstorm|\brain\b|sea state",
    # "deadline" alone is NOT evidence: policy deadlines ("within 30 days") need no clock
    "current_date": r"\btoday\b|current date|today'?s date|days (until|left|remaining)|how long until|"
                    r"\bthis (week|month|year)\b|date[- ]aware|what day|relative to (now|today)",
}


def _evidence_text(req: Requirements, brief: str) -> str:
    # Only human-authored text counts. Unattended default answers are written by the LLM itself, so
    # counting them would let the model's over-claiming back in (docs/ai-usage.md bug 16).
    answers = " ".join(c.answer for c in req.clarifications if c.source == "user")
    return f"{brief}\n{answers}".lower()


def decide_tools(req: Requirements, brief: str, profile: CorpusProfile, llm_proposed: list[str]) -> ToolSelection:
    caps = set(req.canonical_capabilities)
    text = _evidence_text(req, brief)
    csvs = [d for d in profile.docs if d.doc_type == "csv"]
    decisions: list[ToolDecision] = []

    def add(tool: str, ok: bool, reason: str) -> None:
        decisions.append(ToolDecision(tool=tool, accepted=ok, proposed_by_llm=tool in llm_proposed, reason=reason))

    # csv_lookup: needs a CSV in the folder and a tabular need
    if not csvs:
        add("csv_lookup", False, "no CSV file in the document folder")
    elif "tabular_lookup" in caps or sum(d.n_rows for d in csvs) >= 20:
        add("csv_lookup", True, f"CSV present ({', '.join(d.file for d in csvs)}) and tabular lookup needed")
    else:
        add("csv_lookup", False, "small CSV with no tabular-lookup requirement; RAG over rows suffices")

    for tool, cap in (("calculator", "numeric_calculation"), ("weather", "live_weather"),
                      ("current_date", "date_awareness")):
        has_cap = cap in caps
        m = re.search(INTENT_PATTERNS[tool], text)
        if has_cap and m:
            add(tool, True, f"capability '{cap}' required and brief evidences it ('{m.group(0)}')")
        elif has_cap:
            add(tool, False, f"capability '{cap}' claimed by the LLM but no supporting evidence in the brief")
        elif m and tool in llm_proposed:
            add(tool, False, f"brief mentions '{m.group(0)}' but capability '{cap}' not in requirements")
        else:
            add(tool, False, f"capability '{cap}' not required")

    for name in llm_proposed:
        if name not in {d.tool for d in decisions}:
            decisions.append(ToolDecision(tool=name, accepted=False, proposed_by_llm=True,
                                          reason="unknown tool name proposed by the LLM"))
    return ToolSelection(llm_proposed=llm_proposed, decisions=decisions)
