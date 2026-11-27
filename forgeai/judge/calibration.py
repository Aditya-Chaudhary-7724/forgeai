"""Judge calibration: inject synthetic answers with KNOWN verdicts and measure the catch rate.

Probe kinds (built from answerable eval cases, using their evidence chunks as context):
  known_good        - states the key facts and cites the evidence (should PASS)
  hallucinated_fact - same shape but every number/fact is fabricated (should FAIL)
  wrong_refusal     - refuses an answerable question (should FAIL)
We also report what the LLM judge *alone* would have caught, to show the value of the deterministic vetoes.
"""

from __future__ import annotations

import re

from forgeai.judge.judge import judge_case
from forgeai.llm import LLMClient
from forgeai.runner.agent import AgentRuntime
from forgeai.textutil import fuzzy_contains, sentences
from forgeai.schemas import (AgentResponse, CalibrationProbe, CalibrationReport, Citation, EvalSet, RetrievalTrace,
                             RetrievedChunk)

MAX_CASES = 4
FAKE_FACTS = ["requires written approval from the CEO", "is limited to 3 occasions per decade",
              "must be submitted by fax to head office", "is handled by the Lisbon regional board"]


def _perturb(fact: str, k: int) -> str:
    if re.search(r"\d", fact):
        return re.sub(r"\d+(?:\.\d+)?", lambda m: str(round(float(m.group(0)) * 3 + 7, 2)).rstrip("0").rstrip("."), fact)
    return FAKE_FACTS[k % len(FAKE_FACTS)]


def _fabricate(good: str, facts: list[str], k: int) -> str:
    """Replace every key fact inside the good answer with a fabricated one (same wording otherwise)."""
    out = good
    for i, f in enumerate(facts):
        fake = _perturb(f, k + i)
        replaced = re.sub(re.escape(f), fake, out, flags=re.I)
        out = replaced if replaced != out else f"{out} Note: this {fake}."
    return out


def calibrate(runtime: AgentRuntime, evalset: EvalSet, judge_llm: LLMClient | None) -> CalibrationReport:
    oc = runtime.definition.output_contract
    cases = [c for c in evalset.cases if c.category == "answerable" and c.evidence_chunk_ids
             and all(cid in runtime.index.by_id for cid in c.evidence_chunk_ids)][:MAX_CASES]
    probes: list[CalibrationProbe] = []
    llm_only: dict[str, list[bool]] = {"hallucinated_fact": [], "wrong_refusal": []}
    for k, case in enumerate(cases):
        chunks = [runtime.index.by_id[cid] for cid in case.evidence_chunk_ids]
        texts = [c.text for c in chunks]
        trace = RetrievalTrace(queries=[case.question], retrieved=[
            RetrievedChunk(chunk_id=c.id, doc=c.doc, dense_score=1.0, fused_score=1.0) for c in chunks])
        cites = [Citation(doc=c.doc, chunk_id=c.id) for c in chunks]
        # a realistic good answer: the evidence sentences that state the key facts
        good_sents: list[str] = []
        for f in case.key_facts:
            for t in texts:
                s = next((x for x in sentences(t.split("\n", 1)[-1]) if fuzzy_contains(f, x, 0.85)), None)
                if s and s not in good_sents:
                    good_sents.append(s)
                    break
        good = " ".join(good_sents) or "; ".join(case.key_facts)
        variants = {
            "known_good": AgentResponse(answer=good, citations=cites, trace=trace),
            "hallucinated_fact": AgentResponse(answer=_fabricate(good, case.key_facts, k), citations=cites,
                                               trace=trace),
            "wrong_refusal": AgentResponse(answer=oc.refusal_template, refused=True, trace=trace),
        }
        for kind, resp in variants.items():
            res = judge_case(case, resp, texts, judge_llm=judge_llm, embedder=runtime.embedder,
                             refusal_template=oc.refusal_template, must_cite=oc.must_cite_sources)
            probes.append(CalibrationProbe(case_id=case.id, kind=kind, expected_pass=kind == "known_good",  # type: ignore[arg-type]
                                           judged_pass=res.passed, decided_by=res.decided_by, answer=resp.answer))
            if kind in llm_only and judge_llm is not None and not resp.refused:
                from forgeai.judge.judge import llm_grade

                g = llm_grade(case, resp.answer, judge_llm)
                llm_only[kind].append(g is not None and g.verdict == "no")
    def rate(kind: str) -> float:
        ps = [p for p in probes if p.kind == kind]
        return round(sum(not p.judged_pass for p in ps) / len(ps), 3) if ps else 0.0

    good = [p for p in probes if p.kind == "known_good"]
    return CalibrationReport(
        probes=probes,
        catch_rate={"hallucinated_fact": rate("hallucinated_fact"), "wrong_refusal": rate("wrong_refusal")},
        known_good_pass_rate=round(sum(p.judged_pass for p in good) / len(good), 3) if good else None,
        llm_only_catch_rate={k: round(sum(v) / len(v), 3) for k, v in llm_only.items() if v},
    )
