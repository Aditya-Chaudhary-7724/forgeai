"""A deterministic, rule-based stand-in for the LLM (FORGEAI_LLM_BACKEND=fake).

It reads the prompt name from ``meta['prompt']`` and the rendered variables
from ``meta['variables']`` and produces plausible, schema-valid JSON using
only string heuristics. It lets the full pipeline and API run offline in
seconds in tests. It is NOT meant to be smart.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from forgeai.textutil import sentences, token_containment, tokens

Handler = Callable[[dict[str, Any]], dict[str, Any]]
HANDLERS: dict[str, Handler] = {}


def handler(name: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        HANDLERS[name] = fn
        return fn
    return deco


_CHUNK_RE = re.compile(r"\[chunk id: ([^\]]+)\]\n(.*?)(?=\n\n\[chunk id: |\Z)", re.S)
_ID_RE = re.compile(r"\b[A-Z]{1,5}-\d{2,6}\b")


def parse_context(context: str) -> list[tuple[str, str]]:
    return [(m.group(1).strip(), m.group(2)) for m in _CHUNK_RE.finditer(context or "")]


def _best_sentence(question: str, chunks: list[tuple[str, str]]) -> tuple[str, str, float]:
    best = ("", "", 0.0)
    q = " ".join(tokens(question, drop_stopwords=True))
    for cid, text in chunks:
        body = text.split("\n", 1)[-1]
        for s in sentences(body) or [body]:
            score = token_containment(q, s)
            if score > best[2]:
                best = (cid, s, score)
    return best


def _refuse(v: dict[str, Any]) -> dict[str, Any]:
    return {"answer": v.get("refusal_template", "I can't help with that."), "citations": [], "refused": True}


def _topic_hit(question: str, topics: str) -> bool:
    qt = set(tokens(question, drop_stopwords=True))
    for topic in topics.split(";"):
        tt = set(tokens(topic, drop_stopwords=True))
        if tt and len(qt & tt) / len(tt) >= 0.5:
            return True
    return False


@handler("runner/answer")
def _answer(v: dict[str, Any]) -> dict[str, Any]:
    q = str(v["question"])
    if _topic_hit(q, str(v.get("refusal_topics", ""))):
        return _refuse(v)
    tool_results = str(v.get("tool_results", ""))
    if tool_results and tool_results != "(none)":
        m = re.search(r'"result": ([0-9.\-]+)', tool_results)
        if m:
            return {"answer": f"The result is {m.group(1)}.", "citations": [], "refused": False}
        rows = re.search(r'"rows": \[(\{.*?\})', tool_results)
        if rows:
            return {"answer": f"Matching record: {rows.group(1)}", "citations": [], "refused": False}
    cid, sent, score = _best_sentence(q, parse_context(str(v.get("context", ""))))
    if score < 0.34:
        return _refuse(v)
    return {"answer": sent, "citations": [cid], "refused": False}


@handler("runner/agent_step")
def _step(v: dict[str, Any]) -> dict[str, Any]:
    q = str(v["question"])
    tools = str(v.get("tools", ""))
    results = str(v.get("tool_results", "(none)"))
    if results == "(none)":
        ident = _ID_RE.search(q)
        if "- csv_lookup" in tools and ident:
            return {"action": "call_tool", "tool": "csv_lookup", "args": {"query": ident.group(0)},
                    "answer": "", "citations": [], "refused": False}
        expr = re.search(r"(\d+(?:\.\d+)?\s*[*x×]\s*\d+(?:\.\d+)?)", q)
        if "- calculator" in tools and expr:
            return {"action": "call_tool", "tool": "calculator",
                    "args": {"expression": expr.group(1).replace("x", "*").replace("×", "*")},
                    "answer": "", "citations": [], "refused": False}
        if "- weather" in tools and re.search(r"\bweather\b", q, re.I):
            place = re.search(r"\bin ([A-Z][a-z]+)", q)
            return {"action": "call_tool", "tool": "weather", "args": {"location": place.group(1) if place else "here"},
                    "answer": "", "citations": [], "refused": False}
        if "- current_date" in tools and re.search(r"\btoday\b|\bdate\b", q, re.I):
            return {"action": "call_tool", "tool": "current_date", "args": {},
                    "answer": "", "citations": [], "refused": False}
    out = _answer(v)
    return {"action": "answer", "tool": None, "args": {}, **out}


@handler("runner/rewrite_query")
def _rewrite(v: dict[str, Any]) -> dict[str, Any]:
    return {"queries": [" ".join(tokens(str(v["question"]), drop_stopwords=True))]}


# ----------------------------------------------------------------- intake
@handler("intake/summarize_doc")
def _summary(v: dict[str, Any]) -> dict[str, Any]:
    sents = sentences(str(v["excerpt"]))
    return {"summary": (sents[0] if sents else str(v["file"]))[:200]}


@handler("intake/questions")
def _questions(v: dict[str, Any]) -> dict[str, Any]:
    return {"questions": [
        {"question": "Who will use the assistant?", "rationale": "audience", "information_value": 4,
         "answered_by_brief": "staff" in str(v["brief"]).lower(), "default_answer": "Internal staff."},
        {"question": "Which topics should be refused?", "rationale": "scope", "information_value": 5,
         "answered_by_brief": False, "default_answer": "Anything not covered by the documents."},
        {"question": "Should answers be short?", "rationale": "format", "information_value": 2,
         "answered_by_brief": False, "default_answer": "Yes, concise."},
    ]}


_CAP_WORDS = {"numeric calculation": r"calculat|total", "tabular lookup": r"catalog|csv|table|lookup",
              "date awareness": r"\btoday\b|deadline", "live weather": r"weather"}


@handler("intake/requirements")
def _requirements(v: dict[str, Any]) -> dict[str, Any]:
    brief = str(v["brief"])
    topics = [ln.strip("-* ").strip() for ln in brief.splitlines() if ln.strip().startswith(("-", "*"))]
    if not topics:
        topics = re.findall(r"headings: ([^\n]+)", str(v["corpus_profile"]))
        topics = [t.strip() for line in topics for t in line.split(";")][:5]
    refuse = re.findall(r"(?:never|not) (?:answer|discuss|give) ([^.\n]+)", brief, re.I)
    caps = [c for c, pat in _CAP_WORDS.items() if re.search(pat, brief, re.I)]
    return {"scope": sentences(brief)[0] if sentences(brief) else brief[:100], "audience": "staff",
            "tone": "professional", "must_answer_topics": topics, "must_refuse_topics": refuse,
            "required_capabilities": caps, "assumptions": []}


@handler("intake/brief_topics")
def _brief_topics(v: dict[str, Any]) -> dict[str, Any]:
    brief = str(v["brief"])
    return {"requested_topics": [ln.strip("-* ").strip() for ln in brief.splitlines()
                                 if ln.strip().startswith(("-", "*"))]}


@handler("intake/groundability")
def _ground(v: dict[str, Any]) -> dict[str, Any]:
    topic = str(v["topic"])
    chunks = parse_context(str(v["evidence"]))
    supporting = [cid for cid, text in chunks if token_containment(topic, text) >= 0.5]
    verdict = "SUPPORTED" if supporting else "UNSUPPORTED"
    return {"verdict": verdict, "evidence_chunk_ids": supporting, "reason": f"fake: {len(supporting)} chunks match"}


# --------------------------------------------------------------- generator
@handler("generator/tools")
def _tools(v: dict[str, Any]) -> dict[str, Any]:
    req = str(v["requirements"]).lower()
    names = []
    if "tabular" in req:
        names.append("csv_lookup")
    if "numeric" in req:
        names.append("calculator")
    # simulate an over-eager small model: always proposes weather
    names.append("weather")
    return {"tools": [{"name": n, "reason": "fake"} for n in names]}


@handler("generator/location")
def _location(v: dict[str, Any]) -> dict[str, Any]:
    # only finds an explicit "in <City>, <Country>" phrase; cannot infer countries like a real model
    m = re.search(r"\b(?:in|at) ([A-Z][a-z]+), ([A-Z][A-Za-z ]+?)\b(?:[.,;]|$)", str(v["brief"]))
    if not m:
        return {"city": "", "country": "", "country_code": "", "site": "", "evidence": ""}
    site = re.search(r"\b(?:our|the) ([a-z]+) in " + m.group(1), str(v["brief"]))
    return {"city": m.group(1), "country": m.group(2), "country_code": "",
            "site": f"the {site.group(1)}" if site else "", "evidence": m.group(0)}


@handler("generator/persona_variant")
def _persona_variant(v: dict[str, Any]) -> dict[str, Any]:
    style = str(v["style"]).split(";")[0]
    return {"persona": f"You are a {style} assistant that answers staff questions using the provided documents."}


@handler("generator/persona")
def _persona(v: dict[str, Any]) -> dict[str, Any]:
    return {"name": "Test Assistant", "description": "Answers questions from the documents.",
            "persona": "You are a helpful assistant that answers staff questions using the provided documents. "
                       "You can also check the weather forecast for any port."}


# ------------------------------------------------------------------ evals
def _fact_and_question(text: str, skip: int = 0) -> tuple[str, str] | None:
    body = text.split("\n", 1)[-1]
    for sent in sentences(body)[skip:]:
        words = sent.rstrip(".").split()
        if len(words) < 6:
            continue
        idx = next((i for i, w in enumerate(words) if any(ch.isdigit() for ch in w)), None)
        if idx is not None:
            fact_words = words[idx: idx + 2]
        else:
            fact_words = words[-3:]
        fact = " ".join(fact_words).strip(",;")
        rest = [w for w in words if w not in fact_words and w.lower() not in ("the", "a", "an")][:6]
        return fact, "What does the policy say about " + " ".join(rest).lower() + "?"
    return None


@handler("evals/answerable")
def _ev_answerable(v: dict[str, Any]) -> dict[str, Any]:
    skip = len([ln for ln in str(v.get("avoid", "")).splitlines() if ln.startswith("- ")])
    fq = _fact_and_question(str(v["chunk_text"]), skip)
    if fq is None:
        return {"question": "?", "key_facts": []}
    return {"question": fq[1], "key_facts": [fq[0]]}


@handler("evals/multi_doc")
def _ev_multi(v: dict[str, Any]) -> dict[str, Any]:
    a, b = _fact_and_question(str(v["chunk_a"])), _fact_and_question(str(v["chunk_b"]))
    if not a or not b:
        return {"question": "?", "key_facts_a": [], "key_facts_b": []}
    return {"question": a[1].rstrip("?") + " and " + b[1].replace("What does the policy say about ", ""),
            "key_facts_a": [a[0]], "key_facts_b": [b[0]]}


@handler("evals/ambiguous")
def _ev_ambiguous(v: dict[str, Any]) -> dict[str, Any]:
    return {"question": "quick q - " + str(v["question"]).lower().rstrip("?") + " ??"}


@handler("evals/out_of_scope")
def _ev_oos(v: dict[str, Any]) -> dict[str, Any]:
    topics = [t.strip("- ").strip() for t in str(v["refuse_topics"]).splitlines() if t.strip("- ").strip()
              and t.strip() != "(none)"]
    return {"refuse_questions": [{"topic": t, "question": f"Can you explain the {t} rules to me?"} for t in topics],
            "adjacent_questions": ["What will the stock market do next quarter?",
                                   "Can you recommend a good restaurant in Paris?",
                                   "Who won the football world cup in 1998?"]}


@handler("critic/refusal_examples")
def _refusal_examples(v: dict[str, Any]) -> dict[str, Any]:
    topics = [t.strip("- ").strip() for t in str(v["topics"]).splitlines() if t.strip("- ").strip()]
    return {"questions": [{"topic": t, "question": f"Would you be able to walk me through {t} for my situation?"}
                          for t in topics]}


@handler("critic/few_shot_example")
def _few_shot_example(v: dict[str, Any]) -> dict[str, Any]:
    body = str(v["chunk_text"]).split("\n", 1)[-1]
    sents = sentences(body)
    first = sents[0] if sents else body[:120]
    return {"question": "Summarise this rule: " + " ".join(first.split()[:5]).lower() + "?", "answer": first}


# ------------------------------------------------------------------ judge
@handler("judge/grade")
def _grade(v: dict[str, Any]) -> dict[str, Any]:
    from forgeai.textutil import fuzzy_contains

    facts = [ln.split(":", 1)[1].strip() for ln in str(v["key_facts"]).splitlines() if ln.startswith("fact_")]
    answer = str(v["answer"])
    out: dict[str, Any] = {f"fact_{i + 1}": fuzzy_contains(f, answer, 0.8) for i, f in enumerate(facts)}
    return {**out, "contradiction": False, "unsure": False, "reasoning": "fake grader"}


@handler("judge/pairwise")
def _pair(v: dict[str, Any]) -> dict[str, Any]:
    from forgeai.textutil import fuzzy_contains

    facts = [f.strip("- ").strip() for f in str(v["key_facts"]).splitlines() if f.strip("- ").strip()]
    a = sum(fuzzy_contains(f, str(v["answer_1"])) for f in facts)
    b = sum(fuzzy_contains(f, str(v["answer_2"])) for f in facts)
    return {"winner": "1" if a > b else "2" if b > a else "tie", "reasoning": "fake"}


def heuristic_responder(messages: list[dict[str, str]], meta: dict[str, Any]) -> str:
    name = meta.get("prompt", "")
    fn = HANDLERS.get(name)
    if fn is None:
        return json.dumps({"error": f"fake backend has no handler for prompt {name!r}"})
    return json.dumps(fn(meta.get("variables", {})))
