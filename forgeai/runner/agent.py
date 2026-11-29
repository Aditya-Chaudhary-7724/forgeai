"""Generic agent runtime: loads ANY agent_definition.yaml and answers questions.

Pipeline per question (every step recorded in the response trace):
  1. optional query rewriting (LLM) -> list of queries
  2. hybrid retrieval (FAISS + BM25, RRF) with min_score filtering
  3. hand-rolled JSON tool loop (max 3 tool steps) or a single answer call
  4. deterministic post-checks: citation validation, refusal detection,
     length limit, empty-answer handling
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from forgeai.config import Settings, get_settings
from forgeai.llm import LLMClient, LLMError, build_client
from forgeai.rag import HybridIndex, chunk_corpus, get_embedder, load_corpus
from forgeai.rag.embedder import Embedder
from forgeai.rag.loaders import LoadedDoc
from forgeai.refusal import looks_like_refusal
from forgeai.schemas import (AgentDefinition, AgentResponse, Chunk, Citation, RetrievalConfig, RetrievalTrace,
                             ToolCall)
from forgeai.tools.base import ToolContext, ToolError
from forgeai.tools.registry import REGISTRY

MAX_TOOL_STEPS = 3
MAX_CHUNK_CHARS = 1600


class AnswerOut(BaseModel):
    # No defaults on purpose: required fields make Ollama's constrained decoding
    # emit every key (with defaults, the model happily returned "{}").
    answer: str
    citations: list[str]
    refused: bool


class StepOut(BaseModel):
    action: Literal["call_tool", "answer"]
    tool: str | None
    args: dict[str, Any]
    answer: str
    citations: list[str]
    refused: bool


class QueriesOut(BaseModel):
    queries: list[str] = Field(default_factory=list)


def load_definition(path: Path) -> AgentDefinition:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return AgentDefinition.model_validate(data)


def save_definition(defn: AgentDefinition, path: Path) -> None:
    path.write_text(definition_yaml(defn), encoding="utf-8")


class _Dumper(yaml.SafeDumper):
    pass


def _str_repr(dumper: yaml.SafeDumper, value: str) -> yaml.Node:
    # multi-line strings (the system prompt) as readable literal blocks so diffs are line-by-line
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _str_repr)


def definition_yaml(defn: AgentDefinition) -> str:
    return yaml.dump(defn.model_dump(mode="json"), Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)


def _chunk_key(cfg: RetrievalConfig) -> tuple[int, int, int]:
    return (cfg.chunk_size, cfg.chunk_overlap, cfg.table_rows_per_chunk)


class AgentRuntime:
    def __init__(
        self,
        definition: AgentDefinition,
        docs_dir: Path,
        *,
        llm: LLMClient | None = None,
        settings: Settings | None = None,
        embedder: Embedder | None = None,
        _docs: list[LoadedDoc] | None = None,
        _index_cache: dict | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.definition = definition
        self.docs_dir = docs_dir
        self.llm = llm or build_client(self.settings, model=definition.model or None)
        self.embedder = embedder or get_embedder(self.settings)
        self.docs = _docs if _docs is not None else load_corpus(docs_dir)[0]
        self._index_cache: dict[tuple[int, int, int], HybridIndex] = _index_cache if _index_cache is not None else {}
        self.index = self._get_index(definition.retrieval)
        self.tool_ctx = ToolContext(docs_dir=docs_dir, settings=self.settings, tool_config=definition.tool_config,
                                    agent_name=definition.name)
        self._id_values = self._csv_id_values()

    # ------------------------------------------------------------------ setup
    @classmethod
    def from_path(cls, path: Path, **kw: Any) -> "AgentRuntime":
        defn = load_definition(path)
        docs_dir = (path.parent / defn.knowledge.docs_dir).resolve()
        if not docs_dir.exists():
            raise FileNotFoundError(f"knowledge folder not found: {docs_dir}")
        return cls(defn, docs_dir, **kw)

    def _get_index(self, cfg: RetrievalConfig) -> HybridIndex:
        key = _chunk_key(cfg)
        if key not in self._index_cache:
            chunks = chunk_corpus(self.docs, cfg)
            self._index_cache[key] = HybridIndex(chunks, self.embedder)
        return self._index_cache[key]

    def _csv_id_values(self) -> dict[str, tuple[str, set[str]]]:
        """file -> (id column, lower-cased id values) for the deterministic lookup pre-router."""
        from forgeai.intake.profiler import _id_column

        out = {}
        for d in self.docs:
            if d.table is not None and len(d.table):
                col = _id_column(d)
                if col:
                    out[d.file] = (col, set(d.table[col].astype(str).str.strip().str.lower()))
        return out

    def _pre_route(self, question: str) -> ToolCall | None:
        """If the question names an id from a CSV (e.g. a part number), fetch the row BEFORE asking the LLM.

        Mechanical fix for small models that refuse or guess instead of calling csv_lookup.
        """
        d = self.definition
        if not d.tool_policy.pre_route_lookup or "csv_lookup" not in d.tools:
            return None
        toks = {t.lower().strip(".,;:?!()") for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-_./]*", question)}
        for file, (col, values) in self._id_values.items():
            hits = sorted(t for t in toks if t in values)
            if hits:
                args = {"file": file, "filters": {col: hits[0]}}
                call = ToolCall(tool="csv_lookup", args=args)
                try:
                    call.result = REGISTRY["csv_lookup"].run(args, self.tool_ctx)
                except ToolError as exc:
                    call.error = str(exc)
                return call
        return None

    def with_definition(self, definition: AgentDefinition) -> "AgentRuntime":
        """New runtime for a patched definition; reuses loaded docs and any cached index."""
        return AgentRuntime(definition, self.docs_dir, llm=self.llm, settings=self.settings, embedder=self.embedder,
                            _docs=self.docs, _index_cache=self._index_cache)

    # -------------------------------------------------------------- retrieval
    def retrieve(self, question: str) -> tuple[list[Chunk], RetrievalTrace]:
        cfg = self.definition.retrieval
        queries = [question]
        if cfg.query_rewrite:
            try:
                out = self.llm.json("runner/rewrite_query", QueriesOut, question=question,
                                    domain_hint=self.definition.description or self.definition.name, max_tokens=200)
                queries += [q for q in out.queries[:3] if q.strip() and q.strip() != question]
            except LLMError:
                pass  # rewriting is an optimisation; failure falls back to the raw question
        res = self.index.search(queries, cfg)
        chunks = [self.index.by_id[h.chunk_id] for h in res.hits]
        return chunks, RetrievalTrace(queries=queries, retrieved=res.hits, dropped_below_min_score=res.dropped)

    # --------------------------------------------------------------- prompting
    def _common_vars(self) -> dict[str, Any]:
        d = self.definition
        oc = d.output_contract
        topics = "; ".join(d.refusal_policy.refuse_topics) or "(none listed)"
        examples = "\n".join(f'  - "{e.question}"' for e in d.refusal_policy.examples[:8]) or "  (none)"
        fmt = {"plain": "plain prose", "markdown": "concise markdown", "bullets": "short bullet points"}[oc.format]
        shots = "\n".join(f'  Q: {e.question}\n  A: {e.answer}' for e in d.few_shot[:3]) or "  (none)"
        return {"system_prompt": d.system_prompt, "refusal_topics": topics, "refusal_examples": examples,
                "few_shot": shots,
                "refusal_template": oc.refusal_template, "must_cite": "yes" if oc.must_cite_sources else "no",
                "answer_format": fmt, "max_length": oc.max_length}

    @staticmethod
    def _context_block(chunks: list[Chunk]) -> str:
        if not chunks:
            return "(no relevant documents found)"
        return "\n\n".join(f"[chunk id: {c.id}]\n{c.text[:MAX_CHUNK_CHARS]}" for c in chunks)

    @staticmethod
    def _tool_results_block(calls: list[ToolCall]) -> str:
        if not calls:
            return "(none)"
        lines = []
        for i, c in enumerate(calls, 1):
            payload = {"error": c.error} if c.error else c.result
            lines.append(f"{i}. {c.tool}({json.dumps(c.args)}) -> {json.dumps(payload, default=str)[:1500]}")
        return "\n".join(lines)

    def _tools_block(self) -> str:
        out = []
        for name in self.definition.tools:
            t = REGISTRY[name]
            props = ", ".join(f"{k}: {v.get('type', 'any')}" for k, v in t.args_schema.get("properties", {}).items())
            req = t.args_schema.get("required", [])
            example = t.example_args
            home = self.definition.tool_config.weather.default_location if name == "weather" else None
            if home is not None:
                example = {"location": home.label()}
            out.append(f"- {t.name}: {t.description}\n  args: {{{props}}} required: {req}\n"
                       f"  example: {json.dumps({'action': 'call_tool', 'tool': t.name, 'args': example})}")
            if home is not None:
                out.append(f"  default location: {home.label()} (where this agent's users are)")
        csvs = [d.file for d in self.docs if d.doc_type == "csv"]
        if "csv_lookup" in self.definition.tools and csvs:
            cols = {d.file: list(d.table.columns) for d in self.docs if d.table is not None}
            out.append(f"  available CSV files and columns: {json.dumps(cols)}")
        return "\n".join(out)

    # ------------------------------------------------------------------ answer
    def answer(self, question: str) -> AgentResponse:
        t0 = time.perf_counter()
        self._last_question = question
        d = self.definition
        chunks, trace = self.retrieve(question)
        notes: list[str] = []
        calls: list[ToolCall] = []

        if not chunks and not d.tools:
            notes.append("no chunk passed min_score and no tools: deterministic refusal (LLM not called)")
            return AgentResponse(answer=d.output_contract.refusal_template, refused=True, trace=trace, notes=notes,
                                 latency_s=round(time.perf_counter() - t0, 3))

        pre = self._pre_route(question)
        if pre is not None:
            calls.append(pre)
            notes.append(f"pre-routed csv_lookup {pre.args['filters']}")
        base = self._common_vars()
        context = self._context_block(chunks)
        out: AnswerOut | None = None
        try:
            if d.tools:
                for step in range(MAX_TOOL_STEPS + 1):
                    steps_left = MAX_TOOL_STEPS - step
                    if steps_left == 0:
                        break
                    s = self.llm.json("runner/agent_step", StepOut, max_tokens=700, context=context,
                                      tool_results=self._tool_results_block(calls), question=question,
                                      tools=self._tools_block(), steps_left=steps_left, **base)
                    if s.action == "answer" or not s.tool:
                        out = AnswerOut(answer=s.answer, citations=s.citations, refused=s.refused)
                        break
                    args = s.args
                    if s.tool in REGISTRY:
                        # constrained decoding of a free-form object invents keys; keep declared ones only
                        allowed = set(REGISTRY[s.tool].args_schema.get("properties", {}))
                        junk = sorted(set(args) - allowed)
                        if junk:
                            notes.append(f"dropped undeclared args for {s.tool}: {junk}")
                        args = {k: v for k, v in args.items() if k in allowed}
                    call = ToolCall(tool=s.tool, args=args)
                    if any(c.tool == call.tool and c.args == call.args for c in calls):
                        notes.append(f"repeated tool call {call.tool} stopped the loop")
                        break
                    if s.tool not in d.tools:
                        call.error = f"tool '{s.tool}' is not available; available: {d.tools}"
                    else:
                        try:
                            call.result = REGISTRY[s.tool].run(args, self.tool_ctx)
                        except ToolError as exc:
                            call.error = str(exc)
                        except Exception as exc:  # tools must never crash the agent
                            call.error = f"tool failed: {type(exc).__name__}: {exc}"[:300]
                    calls.append(call)
            if out is None:
                out = self.llm.json("runner/answer", AnswerOut, max_tokens=700, context=context,
                                    tool_results=self._tool_results_block(calls), question=question, **base)
        except LLMError as exc:
            notes.append(f"LLM failure, returned refusal: {exc}"[:300])
            return AgentResponse(answer=d.output_contract.refusal_template, refused=True, tool_calls=calls,
                                 trace=trace, notes=notes, latency_s=round(time.perf_counter() - t0, 3))
        resp = self._postprocess(out, chunks, calls, trace, notes)
        resp.latency_s = round(time.perf_counter() - t0, 3)
        return resp

    @staticmethod
    def _state_tool_locations(answer: str, calls: list[ToolCall], notes: list[str]) -> str:
        """A tool result that reports a resolved ``location`` must be named in the answer (models tend to echo
        the place from the question instead, e.g. a site name the tool did not actually use)."""
        for c in calls:
            res = c.result if isinstance(c.result, dict) else {}
            place = str(res.get("location") or "")
            city = place.split(",")[0].strip()
            if not city or re.search(r"(?<!\w)" + re.escape(city) + r"(?!\w)", answer, re.I):
                continue
            asked = str(res.get("requested_location") or "").strip()
            if asked and asked.casefold() in answer.casefold():
                answer = re.sub(re.escape(asked), place, answer, count=1, flags=re.I)
                notes.append(f"{c.tool}: answer named '{asked}' but the result is for '{place}'; corrected")
            else:
                answer = f"{answer.rstrip()} (Location: {place}.)"
                notes.append(f"{c.tool}: answer did not name the resolved location '{place}'; appended")
        return answer

    def _postprocess(self, out: AnswerOut, chunks: list[Chunk], calls: list[ToolCall], trace: RetrievalTrace,
                     notes: list[str]) -> AgentResponse:
        oc = self.definition.output_contract
        answer = (out.answer or "").strip()
        refused = bool(out.refused)
        if not answer:
            answer, refused = oc.refusal_template, True
            notes.append("empty answer replaced by refusal template")
        if not refused and looks_like_refusal(answer, oc.refusal_template):
            refused = True
            notes.append("refusal language detected; refused flag set to true")
        # citations: keep only ids that were actually retrieved (models invent ids)
        by_id = {c.id: c for c in chunks}
        by_doc: dict[str, Chunk] = {}
        for c in chunks:
            by_doc.setdefault(c.doc, c)
        cites: list[Citation] = []
        for raw in out.citations:
            cid = str(raw).strip().strip("[]").replace("chunk id:", "").strip()
            c = by_id.get(cid) or by_doc.get(cid)
            if c is None:
                notes.append(f"dropped citation not in retrieved context: {cid!r}")
                continue
            if all(x.chunk_id != c.id for x in cites):
                cites.append(Citation(doc=c.doc, chunk_id=c.id))
        if refused:
            cites = []
        if oc.strip_ungrounded and not refused:
            from forgeai.judge.deterministic import groundedness, tool_context

            ctx = [c.text for c in chunks] + tool_context(AgentResponse(answer="", tool_calls=calls))
            _, bad = groundedness(answer, ctx, self.embedder, self._last_question)
            if bad:
                kept = answer
                for sent in bad:
                    kept = kept.replace(sent, "")
                kept = re.sub(r"\s{2,}", " ", kept).strip(" .;,")
                notes.append(f"stripped {len(bad)} ungrounded sentence(s)")
                if len(kept.split()) < 3:
                    answer, refused, cites = oc.refusal_template, True, []
                    notes.append("nothing grounded remained: refusal")
                else:
                    answer = kept + ("." if not kept.endswith((".", "!", "?")) else "")
        area = [c.result["message"] for c in calls if isinstance(c.result, dict) and c.result.get("out_of_area")]
        got_weather = any(isinstance(c.result, dict) and c.result.get("location") for c in calls)
        if area and not got_weather and area[0].casefold() not in answer.casefold():
            # explicit request for another place: say what the agent covers instead of a refusal or a guess
            answer, refused, cites = area[0], True, []
            notes.append("tool reported an out-of-area request; answer replaced by its message")
        if not refused:
            answer = self._state_tool_locations(answer, calls, notes)
        words = answer.split()
        if len(words) > oc.max_length:
            answer = " ".join(words[: oc.max_length]) + " …"
            notes.append(f"answer truncated to {oc.max_length} words")
        return AgentResponse(answer=answer, citations=cites, tool_calls=calls, refused=refused, trace=trace,
                             notes=notes)
