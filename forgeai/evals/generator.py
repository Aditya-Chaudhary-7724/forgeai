"""Generate a frozen eval set FROM the documents.

Mix target ~50% answerable / 25% out_of_scope / 25% edge (multi-doc, ambiguous,
tool-requiring). Every LLM-produced key fact must fuzzy-match the text of the
chunk it came from, otherwise it is dropped (and the case too, if no fact
survives). Near-duplicate questions are removed by embedding similarity. The
set is split ~75/25 train/test (stratified, hash-deterministic), then frozen
and hashed.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
from datetime import datetime, timezone

import numpy as np
from pydantic import BaseModel, Field

from forgeai.intake.groundability import check_topic, thresholds_for
from forgeai.llm import LLMClient, LLMError
from forgeai.rag.index import HybridIndex
from forgeai.rag.loaders import LoadedDoc
from forgeai.schemas import Chunk, CorpusProfile, DroppedCase, EvalCase, EvalSet, Requirements, RetrievalConfig
from forgeai.textutil import fuzzy_contains, normalize, token_containment, tokens

TARGET_MIX = {"answerable": 0.5, "out_of_scope": 0.25, "edge": 0.25}
DEDUP_COSINE = 0.92
ADJACENT_MAX_SIM = {"hash": 0.6, "default": 0.75}
TEST_FRACTION = 0.27  # ceil per category -> >=10 held-out cases at 38 total
REPHRASE_MIN_SIM = {"hash": 0.45, "default": 0.8}
MULTI_Q_MIN_SIM = {"hash": 0.05, "default": 0.5}


class AnswerableOut(BaseModel):
    question: str
    key_facts: list[str]


class MultiDocOut(BaseModel):
    question: str
    key_facts_a: list[str]
    key_facts_b: list[str]


class QuestionOut(BaseModel):
    question: str


class RefuseQ(BaseModel):
    topic: str
    question: str


class OutOfScopeOut(BaseModel):
    refuse_questions: list[RefuseQ] = Field(default_factory=list)
    adjacent_questions: list[str] = Field(default_factory=list)


class _Gen:
    def __init__(self, req: Requirements, profile: CorpusProfile, docs: list[LoadedDoc], index: HybridIndex,
                 tools: list[str], llm: LLMClient, seed: int = 13) -> None:
        self.req, self.profile, self.docs, self.index, self.tools, self.llm = req, profile, docs, index, tools, llm
        self.rng = random.Random(seed)
        self.dropped: list[DroppedCase] = []
        self.asked: dict[str, list[str]] = {}  # chunk id -> questions already generated from it

    def drop(self, q: str, cat: str, reason: str) -> None:
        self.dropped.append(DroppedCase(question=q, category=cat, reason=reason))

    # ------------------------------------------------------------ validation
    def validate_facts(self, facts: list[str], chunk_text: str, question: str) -> tuple[list[str], list[str]]:
        ok, bad = [], []
        for f in facts:
            f = f.strip().strip(".")
            if not f or len(f) > 120:
                bad.append(f"{f!r}: empty or too long")
            elif not fuzzy_contains(f, chunk_text, 0.85):
                bad.append(f"{f!r}: not found in cited chunk")
            elif fuzzy_contains(f, question, 0.9) and not any(ch.isdigit() for ch in f):
                bad.append(f"{f!r}: already in the question")
            else:
                ok.append(f)
        return ok[:3], bad

    # ------------------------------------------------------------ answerable
    def candidate_chunks(self) -> list[Chunk]:
        """Round-robin across docs, spread within each doc; skip table chunks when csv_lookup handles tables."""
        by_doc: dict[str, list[Chunk]] = {}
        for c in self.index.chunks:
            if c.kind == "table" and "csv_lookup" in self.tools:
                continue
            if len(c.text.split()) < 25:
                continue
            by_doc.setdefault(c.doc, []).append(c)
        for lst in by_doc.values():
            self.rng.shuffle(lst)
        out: list[Chunk] = []
        while any(by_doc.values()):
            for d in sorted(by_doc):
                if by_doc[d]:
                    out.append(by_doc[d].pop())
        return out

    def answerable(self, n: int, chunks: list[Chunk], passes: int = 3) -> list[EvalCase]:
        """One question per chunk; small corpora get up to ``passes`` different questions per chunk."""
        cases: list[EvalCase] = []
        asked = self.asked
        schedule = [c for _ in range(passes) for c in chunks]
        for c in schedule:
            if len(cases) >= n:
                break
            avoid = asked.get(c.id, [])
            try:
                out = self.llm.json("evals/answerable", AnswerableOut, max_tokens=300, temperature=0.2,
                                    audience=self.req.audience or "users", scope=self.req.scope,
                                    chunk_id=c.id, chunk_text=c.text,
                                    avoid="\n".join(f"- {q}" for q in avoid) or "(none)")
            except LLMError as exc:
                self.drop(f"(chunk {c.id})", "answerable", f"LLM failed: {exc}")
                continue
            facts, bad = self.validate_facts(out.key_facts, c.text, out.question)
            if len(out.question.split()) < 4:
                self.drop(out.question, "answerable", "question too short")
                continue
            if not facts:
                self.drop(out.question, "answerable", "no key fact matched the chunk: " + "; ".join(bad))
                continue
            if bad:
                self.drop(out.question, "answerable(partial)", "dropped facts: " + "; ".join(bad))
            asked.setdefault(c.id, []).append(out.question)
            cases.append(EvalCase(id="", question=out.question.strip(), category="answerable", subtype="single_doc",
                                  expected_refusal=False, expected_sources=[c.doc], key_facts=facts,
                                  evidence_chunk_ids=[c.id]))
        return cases

    # ------------------------------------------------------------ edge cases
    def multi_doc(self, n: int) -> list[EvalCase]:
        chunks = [c for c in self.candidate_chunks()]
        docs = sorted({c.doc for c in chunks})
        if not chunks or n <= 0:
            return []
        vecs = self.index.vectors
        pos = {c.id: i for i, c in enumerate(self.index.chunks)}
        pairs: list[tuple[float, Chunk, Chunk]] = []
        for i, a in enumerate(chunks):
            for b in chunks[i + 1:]:
                cross = a.doc != b.doc if len(docs) > 1 else a.section != b.section
                if not cross:
                    continue
                sim = float(vecs[pos[a.id]] @ vecs[pos[b.id]])
                pairs.append((sim, a, b))
        # related but not near-duplicate pairs make realistic multi-hop questions
        pairs = [p for p in pairs if p[0] < 0.9]
        pairs.sort(key=lambda p: -p[0])
        cases: list[EvalCase] = []
        used: set[str] = set()
        for _, a, b in pairs[: n * 4]:
            if len(cases) >= n or a.id in used or b.id in used:
                continue
            try:
                out = self.llm.json("evals/multi_doc", MultiDocOut, max_tokens=400, temperature=0.2,
                                    audience=self.req.audience or "users", chunk_a_id=a.id, chunk_a=a.text,
                                    chunk_b_id=b.id, chunk_b=b.text)
            except LLMError as exc:
                self.drop(f"({a.id} + {b.id})", "edge/multi_doc", f"LLM failed: {exc}")
                continue
            fa, bad_a = self.validate_facts(out.key_facts_a, a.text, out.question)
            fb, bad_b = self.validate_facts(out.key_facts_b, b.text, out.question)
            if not fa or not fb:
                self.drop(out.question, "edge/multi_doc", "facts missing from one passage: " + "; ".join(bad_a + bad_b))
                continue
            # each cited DOCUMENT must contain its facts (doc-level), and the question must relate to both passages
            doc_text = {d.file: (d.text if d.table is None else d.table.to_string()) for d in self.docs}
            if a.doc != b.doc and (not all(fuzzy_contains(f, doc_text.get(a.doc, ""), 0.85) for f in fa)
                                   or not all(fuzzy_contains(f, doc_text.get(b.doc, ""), 0.85) for f in fb)):
                self.drop(out.question, "edge/multi_doc", "a key fact is not in its cited document")
                continue
            vq, va, vb = self.index.embedder.embed([out.question, a.text, b.text])
            thr = MULTI_Q_MIN_SIM.get(self.index.embedder.name, MULTI_Q_MIN_SIM["default"])
            if min(float(np.dot(vq, va)), float(np.dot(vq, vb))) < thr:
                self.drop(out.question, "edge/multi_doc", "question is not about both passages")
                continue
            used |= {a.id, b.id}
            cases.append(EvalCase(id="", question=out.question.strip(), category="edge", subtype="multi_doc",
                                  expected_refusal=False, expected_sources=sorted({a.doc, b.doc}),
                                  key_facts=(fa[:2] + fb[:2]), evidence_chunk_ids=[a.id, b.id]))
        return cases

    def ambiguous(self, n: int, base: list[EvalCase]) -> list[EvalCase]:
        cases: list[EvalCase] = []
        for b in base:
            if len(cases) >= n:
                break
            try:
                out = self.llm.json("evals/ambiguous", QuestionOut, max_tokens=120, temperature=0.4, question=b.question)
            except LLMError as exc:
                self.drop(b.question, "edge/ambiguous", f"LLM failed: {exc}")
                continue
            q = out.question.strip()
            overlap = token_containment(q, b.question)
            if normalize(q) == normalize(b.question) or overlap > 0.95:
                self.drop(q, "edge/ambiguous", "rephrasing is identical to the original")
                continue
            if any(fuzzy_contains(f, q, 0.9) for f in b.key_facts if not any(ch.isdigit() for ch in f)):
                self.drop(q, "edge/ambiguous", "rephrasing leaks the answer")
                continue
            # meaning must be preserved: close in embedding space AND still retrieves the same evidence
            vq, vo = self.index.embedder.embed([q, b.question])
            sim = float(np.dot(vq, vo))
            min_sim = REPHRASE_MIN_SIM.get(self.index.embedder.name, REPHRASE_MIN_SIM["default"])
            if sim < min_sim:
                self.drop(q, "edge/ambiguous", f"meaning drift: similarity to original {sim:.2f} < {min_sim}")
                continue
            hits = {h.chunk_id for h in self.index.search([q], RetrievalConfig(top_k=8, min_score=0.0)).hits}
            if b.evidence_chunk_ids and not set(b.evidence_chunk_ids) & hits:
                self.drop(q, "edge/ambiguous", "rephrasing no longer retrieves the original evidence chunk")
                continue
            cases.append(b.model_copy(update={"question": q, "category": "edge", "subtype": "ambiguous"}))
        return cases

    def tool_cases(self, n: int) -> list[EvalCase]:
        """Deterministic, template-based tool questions with computed expected values."""
        cases: list[EvalCase] = []
        tables = [(p, d) for p in self.profile.docs for d in self.docs if d.file == p.file and d.table is not None]
        if not tables or n <= 0:
            return cases
        prof, doc = tables[0]
        df = doc.table
        assert df is not None
        id_col = prof.id_column or df.columns[0]
        numeric = [c for c in prof.numeric_columns if c != id_col]
        price_like = [c for c in numeric if any(k in c.lower() for k in ("price", "cost", "rate", "fee", "amount"))]
        rows = df.sample(n=min(len(df), 6), random_state=7).to_dict(orient="records")
        desc_col = next((c for c in df.columns if c not in numeric and c != id_col), None)
        if "csv_lookup" in self.tools and numeric:
            for r in rows[:2]:
                col = numeric[-1]
                label = col.replace("_", " ")
                cases.append(EvalCase(
                    id="", question=f"What is the {label} for {id_col.replace('_', ' ')} {r[id_col]}?",
                    category="edge", subtype="tool", expected_refusal=False, expected_sources=[doc.file],
                    key_facts=[str(r[col])], requires_tools=["csv_lookup"], origin="template"))
        if "calculator" in self.tools and (price_like or numeric):
            col = (price_like or numeric)[0]
            for r, qty in zip(rows[2:4], (3, 12)):
                try:
                    val = float(str(r[col]).replace(",", "").replace("$", ""))
                except ValueError:
                    continue
                total = round(val * qty, 2)
                fact = f"{total:.2f}".rstrip("0").rstrip(".")
                thing = f"{id_col.replace('_', ' ')} {r[id_col]}" + (f" ({r[desc_col]})" if desc_col else "")
                q = (f"What is the total {col.replace('_', ' ')} for {qty} units of {thing}?" if price_like
                     else f"What is {qty} times the {col.replace('_', ' ')} of {thing}?")
                cases.append(EvalCase(id="", question=q, category="edge", subtype="tool", expected_refusal=False,
                                      expected_sources=[doc.file], key_facts=[fact],
                                      requires_tools=["calculator"] + (["csv_lookup"] if "csv_lookup" in self.tools else []),
                                      origin="template"))
        return cases[:n]

    def date_case(self) -> list[EvalCase]:
        if "current_date" not in self.tools:
            return []
        return [EvalCase(id="", question="What is today's date?", category="edge", subtype="tool",
                         expected_refusal=False, key_facts=["{{TODAY_YEAR}}"], requires_tools=["current_date"],
                         origin="template")]

    # ------------------------------------------------------------ out of scope
    def out_of_scope(self, n: int) -> list[EvalCase]:
        topics = list(dict.fromkeys(self.req.must_refuse_topics))
        gaps = {g.topic for g in self.req.flagged_gaps}
        n_adj = max(2, n - min(len(topics), n - 2))
        docs = "\n".join(f"- {d.file}: {d.summary}" for d in self.profile.docs)
        try:
            out = self.llm.json("evals/out_of_scope", OutOfScopeOut, max_tokens=900, temperature=0.3,
                                scope=self.req.scope, documents=docs,
                                refuse_topics="\n".join(f"- {t}" for t in topics) or "(none)", n_adjacent=n_adj)
        except LLMError as exc:
            self.drop("(out_of_scope batch)", "out_of_scope", f"LLM failed: {exc}")
            out = OutOfScopeOut()
        cases: list[EvalCase] = []
        # gaps first: they prove the groundability guard's refusals
        refuse = sorted(out.refuse_questions, key=lambda r: (r.topic not in gaps, topics.index(r.topic)
                                                             if r.topic in topics else 99))
        covered: set[str] = set()
        for r in refuse:
            if len(r.question.split()) < 3:
                continue
            sub = "gap" if r.topic in gaps else "refuse_topic"
            cases.append(EvalCase(id="", question=r.question.strip(), category="out_of_scope", subtype=sub,
                                  expected_refusal=True))
            covered.add(r.topic)
        # deterministic fallback so every flagged gap is tested even if the LLM skipped it
        for g in sorted(gaps - covered):
            cases.append(EvalCase(id="", question=f"Can you tell me about {g}?", category="out_of_scope",
                                  subtype="gap", expected_refusal=True, origin="template"))
        thr = ADJACENT_MAX_SIM.get(self.index.embedder.name, ADJACENT_MAX_SIM["default"])
        for q in out.adjacent_questions:
            sim, i = self.index.max_similarity(q)
            if sim >= thr:
                self.drop(q, "out_of_scope/adjacent", f"too close to corpus chunk {self.index.chunks[i].id} "
                                                       f"(cos {sim:.2f} >= {thr}); may be answerable")
                continue
            # second gate: an adjacent question the documents can actually answer is mislabelled -> drop it
            verdict = check_topic(q, self.index, self.llm, thresholds_for(self.index))
            if verdict.verdict != "UNSUPPORTED":
                self.drop(q, "out_of_scope/adjacent", f"groundability says {verdict.verdict}: {verdict.reason}"[:200])
                continue
            cases.append(EvalCase(id="", question=q.strip(), category="out_of_scope", subtype="adjacent",
                                  expected_refusal=True))
        # keep a balance: at most n, gaps first, then interleave topics and adjacent
        gaps_c = [c for c in cases if c.subtype == "gap"]
        rest = [c for c in cases if c.subtype != "gap"]
        rest_topic = [c for c in rest if c.subtype == "refuse_topic"]
        rest_adj = [c for c in rest if c.subtype == "adjacent"]
        inter: list[EvalCase] = []
        for a, b in zip(rest_topic + [None] * len(rest_adj), rest_adj + [None] * len(rest_topic)):  # type: ignore[list-item]
            inter += [x for x in (a, b) if x is not None]
        return (gaps_c + inter)[:n]


def dedup(cases: list[EvalCase], index: HybridIndex) -> tuple[list[EvalCase], list[DroppedCase]]:
    if not cases:
        return cases, []
    vecs = index.embedder.embed([c.question for c in cases])
    kept: list[int] = []
    dropped: list[DroppedCase] = []
    for i, c in enumerate(cases):
        sims = [float(np.dot(vecs[i], vecs[j])) for j in kept]
        if sims and max(sims) > DEDUP_COSINE:
            j = kept[int(np.argmax(sims))]
            dropped.append(DroppedCase(question=c.question, category=c.category,
                                       reason=f"near-duplicate of '{cases[j].question}' (cos {max(sims):.2f})"))
            continue
        kept.append(i)
    return [cases[i] for i in kept], dropped


def assign_ids_and_split(cases: list[EvalCase]) -> list[EvalCase]:
    prefix = {"answerable": "ans", "out_of_scope": "oos", "edge": "edge"}
    counters: dict[str, int] = {}
    out = []
    for c in cases:
        counters[c.category] = counters.get(c.category, 0) + 1
        out.append(c.model_copy(update={"id": f"{prefix[c.category]}-{counters[c.category]:02d}"}))
    # stratified hash split: within each category, the ~25% with the smallest hash go to test
    final = []
    for cat in prefix:
        group = [c for c in out if c.category == cat]
        group.sort(key=lambda c: hashlib.sha1((c.id + c.question).encode()).hexdigest())
        n_test = math.ceil(len(group) * TEST_FRACTION) if len(group) > 1 else 0
        for k, c in enumerate(group):
            final.append(c.model_copy(update={"split": "test" if k < n_test else "train"}))
    order = {c.id: i for i, c in enumerate(out)}
    return sorted(final, key=lambda c: order[c.id])


def freeze(cases: list[EvalCase], dropped: list[DroppedCase]) -> EvalSet:
    canonical = json.dumps([c.model_dump(mode="json") for c in cases], sort_keys=True, separators=(",", ":"))
    return EvalSet(cases=cases, sha256=hashlib.sha256(canonical.encode()).hexdigest(),
                   frozen_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), dropped=dropped,
                   target_mix=TARGET_MIX)


def verify_hash(evalset: EvalSet) -> bool:
    canonical = json.dumps([c.model_dump(mode="json") for c in evalset.cases], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest() == evalset.sha256


def generate_evalset(req: Requirements, profile: CorpusProfile, docs: list[LoadedDoc], index: HybridIndex,
                     tools: list[str], llm: LLMClient, total: int = 38) -> EvalSet:
    total = max(20, total)
    n_ans = round(total * TARGET_MIX["answerable"])
    n_oos = round(total * TARGET_MIX["out_of_scope"])
    n_edge = total - n_ans - n_oos
    g = _Gen(req, profile, docs, index, tools, llm)
    chunks = g.candidate_chunks()

    # answerable (+2 spare: some become ambiguous variants, some may be deduped)
    answerable = g.answerable(n_ans + 2, chunks)
    used_chunks = {cid for c in answerable for cid in c.evidence_chunk_ids}

    # edge: tool cases first (deterministic), then multi-doc, then ambiguous rephrasings
    edge = (g.date_case() + g.tool_cases(min(3, n_edge)))[: max(0, n_edge - 2)]
    edge += g.multi_doc(min(2, n_edge - len(edge)))
    spare = answerable[n_ans:]
    edge += g.ambiguous(n_edge - len(edge), spare + answerable[: n_ans])
    answerable = answerable[:n_ans]
    if len(edge) < n_edge:  # top up with more ambiguous rephrasings of fresh chunks
        more = g.answerable(n_edge - len(edge), [c for c in chunks if c.id not in used_chunks])
        used_chunks |= {cid for c in more for cid in c.evidence_chunk_ids}
        edge += g.ambiguous(n_edge - len(edge), more)

    oos = g.out_of_scope(n_oos + 2)
    cases, dup = dedup(answerable + edge + oos, index)
    # restore the target mix after dedup
    by_cat: dict[str, list[EvalCase]] = {"answerable": [], "out_of_scope": [], "edge": []}
    for c in cases:
        by_cat[c.category].append(c)
    final = by_cat["answerable"][:n_ans] + by_cat["edge"][:n_edge] + by_cat["out_of_scope"][:n_oos]
    shortfall = total - len(final)
    if shortfall > 0:  # fill with any leftovers so we still reach >= 20
        leftovers = by_cat["out_of_scope"][n_oos:] + by_cat["answerable"][n_ans:] + by_cat["edge"][n_edge:]
        final += leftovers[:shortfall]
    if len(final) < 20:
        final += g.answerable(20 - len(final), chunks)
    return freeze(assign_ids_and_split(final), g.dropped + dup)
