"""Intake interviewer: clarifying questions -> answers (human or defaults) -> requirements."""

from __future__ import annotations

from typing import Callable

from pydantic import BaseModel

from forgeai.llm import LLMClient, LLMError
from forgeai.schemas import (Clarification, ClarifyingQuestion, CorpusProfile, QuestionList, Requirements,
                             RequirementsDraft)
from forgeai.textutil import slugify, token_containment, tokens
from forgeai.tools.registry import canonical_capabilities

MAX_QUESTIONS = 5
MAX_TOPICS = 14

# Asker: (question, default_answer) -> answer text. Interactive CLI passes a Rich prompt.
Asker = Callable[[ClarifyingQuestion], str]


def _fallback_questions(brief: str) -> list[ClarifyingQuestion]:
    """Used only if the LLM fails twice: a small generic bank, filtered by what the brief mentions."""
    bank = [
        ("Who exactly will use this assistant?", "audience", ("staff", "employee", "user", "customer", "team", "engineer")),
        ("Which topics must the assistant refuse to discuss?", "refusal scope", ("refuse", "decline", "not answer", "out of scope")),
        ("What tone and answer length should it use?", "tone", ("tone", "concise", "formal", "friendly")),
        ("Does it need to calculate totals or compare numbers?", "capabilities", ("calculat", "total", "sum", "cost")),
        ("Should answers always cite the source document?", "output", ("cite", "citation", "source")),
    ]
    low = brief.lower()
    out = []
    for q, why, keys in bank:
        if not any(k in low for k in keys):
            out.append(ClarifyingQuestion(question=q, rationale=why, information_value=3,
                                          default_answer="Use best judgement based on the brief and documents."))
    return out


def select_questions(candidates: list[ClarifyingQuestion], brief: str) -> tuple[list[ClarifyingQuestion], list[str]]:
    """Deterministic: drop questions the brief answers, dedup, sort by information value, cap at 5."""
    log: list[str] = []
    kept: list[ClarifyingQuestion] = []
    for c in sorted(candidates, key=lambda c: -c.information_value):
        if c.answered_by_brief:
            log.append(f"skipped (answered by brief): {c.question}")
            continue
        if not c.question.strip():
            continue
        if any(token_containment(c.question, k.question) >= 0.8 for k in kept):
            log.append(f"skipped (duplicate): {c.question}")
            continue
        kept.append(c)
    if len(kept) > MAX_QUESTIONS:
        log += [f"skipped (low information value {c.information_value}): {c.question}" for c in kept[MAX_QUESTIONS:]]
    return kept[:MAX_QUESTIONS], log


def generate_questions(brief: str, profile: CorpusProfile, llm: LLMClient) -> tuple[list[ClarifyingQuestion], list[str]]:
    try:
        out = llm.json("intake/questions", QuestionList, max_tokens=1200, brief=brief,
                       corpus_profile=profile.brief_text())
        candidates = out.questions
        source = "llm"
    except LLMError as exc:
        candidates = _fallback_questions(brief)
        source = f"fallback ({exc})"
    selected, log = select_questions(candidates, brief)
    return selected, [f"question source: {source}"] + log


def interview(questions: list[ClarifyingQuestion], asker: Asker | None) -> list[Clarification]:
    out = []
    for q in questions:
        if asker is None:
            out.append(Clarification(question=q.question, answer=q.default_answer or "No preference; use best judgement.",
                                     source="default", information_value=q.information_value))
        else:
            ans = asker(q).strip()
            out.append(Clarification(question=q.question, answer=ans or q.default_answer,
                                     source="user" if ans else "default", information_value=q.information_value))
    return out


def _fallback_topics(profile: CorpusProfile) -> list[str]:
    topics: list[str] = []
    for d in profile.docs:
        topics += d.headings[:3] if d.headings else [f"records in {d.file}"]
    return topics[:MAX_TOPICS]


class _BriefTopics(BaseModel):
    requested_topics: list[str]


def _same_topic(a: str, b: str) -> bool:
    return token_containment(a, b) >= 0.67 or token_containment(b, a) >= 0.67


# Words that describe answers/documents rather than subject matter. A "topic" made only of these is a
# style requirement ("cite the document source"), not something a user asks about. Domain-neutral.
META_WORDS = {"document", "documents", "doc", "docs", "source", "sources", "citation", "citations", "cite", "reference",
              "references", "entry", "entries", "catalogue", "catalog", "record", "records", "answer", "answers",
              "response", "responses", "tone", "format", "precision", "precise", "length", "style", "file", "files"}


def is_meta_topic(topic: str) -> bool:
    toks = tokens(topic, drop_stopwords=True)
    return bool(toks) and all(t in META_WORDS for t in toks)


def merge_requested_topics(req: Requirements, requested: list[str]) -> Requirements:
    """Topics the brief explicitly requests must reach the groundability guard.

    The requirements LLM sometimes pre-emptively moves a requested-but-undocumented topic into
    must_refuse (it 'knows' the docs lack it). That would bypass the guard and hide the gap, so any
    requested topic is (re)added to must_answer and removed from must_refuse; the guard decides.
    """
    req = req.model_copy(deep=True)
    ordered: list[str] = []  # the brief's own topics first, so a cap can never drop them
    for t in requested:
        t = t.strip()
        if not t:
            continue
        if is_meta_topic(t):
            req.assumptions.append(f"ignored style requirement extracted as a topic: '{t}'")
            continue
        clash = [r for r in req.must_refuse_topics if _same_topic(t, r)]
        if clash:
            req.must_refuse_topics = [r for r in req.must_refuse_topics if r not in clash]
            req.assumptions.append(f"brief explicitly requests '{t}'; removed from refusals {clash} so the "
                                   "groundability guard decides")
        if not any(_same_topic(t, a) for a in ordered):
            ordered.append(t)
    for a in req.must_answer_topics:
        if not any(_same_topic(a, o) for o in ordered):
            ordered.append(a)
    req.must_answer_topics = ordered
    return req


def build_requirements(brief: str, profile: CorpusProfile, clarifications: list[Clarification],
                       llm: LLMClient) -> Requirements:
    qa = "\n".join(f"- {c.question} -> {c.answer} ({c.source})" for c in clarifications) or "(none)"
    try:
        draft = llm.json("intake/requirements", RequirementsDraft, max_tokens=1200, brief=brief,
                         corpus_profile=profile.brief_text(), clarifications=qa)
    except LLMError as exc:
        draft = RequirementsDraft(scope=brief.strip().split("\n")[0][:300], assumptions=[f"requirements LLM failed: {exc}"])
    req = Requirements(**draft.model_dump())
    try:
        requested = llm.json("intake/brief_topics", _BriefTopics, max_tokens=400, brief=brief).requested_topics
    except LLMError:
        requested = []
    req = merge_requested_topics(req, requested[:MAX_TOPICS])
    # ---- deterministic normalisation
    if not req.must_answer_topics:
        req.must_answer_topics = _fallback_topics(profile)
        req.assumptions.append("must_answer_topics empty from LLM; derived from document headings")
    if len(req.must_answer_topics) > MAX_TOPICS:
        req.assumptions.append(f"must_answer_topics capped at {MAX_TOPICS}")
        req.must_answer_topics = req.must_answer_topics[:MAX_TOPICS]
    # a topic can't be both answered and refused; refusal wins only if the brief says so
    answer_set = {t.lower() for t in req.must_answer_topics}
    req.must_refuse_topics = [t for t in req.must_refuse_topics if t.lower() not in answer_set][:MAX_TOPICS]
    req.canonical_capabilities = canonical_capabilities(req.required_capabilities)
    req.clarifications = clarifications
    for c in clarifications:
        if c.source == "default":
            req.assumptions.append(f"Unattended default for '{c.question}': {c.answer}")
    name_tokens = [t for t in tokens(req.scope, drop_stopwords=True) if not t.isdigit()][:4]
    req.agent_name = slugify(" ".join(name_tokens) or "assistant")
    return req
