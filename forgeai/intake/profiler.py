"""Profile a document folder: files, types, headings/columns, short summaries."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from forgeai.llm import LLMClient, LLMError
from forgeai.rag.chunker import is_heading, render_row
from forgeai.rag.loaders import LoadedDoc, load_corpus
from forgeai.schemas import CorpusProfile, DocProfile
from forgeai.textutil import sentences

EXCERPT_WORDS = 600
MAX_SUMMARY_WORDS = 60


class SummaryOut(BaseModel):
    summary: str


def _numeric(values: list[str]) -> bool:
    vals = [v for v in values if str(v).strip()]
    if not vals:
        return False
    ok = 0
    for v in vals:
        try:
            float(str(v).replace(",", "").replace("$", ""))
            ok += 1
        except ValueError:
            pass
    return ok / len(vals) >= 0.9


def _id_column(doc: LoadedDoc) -> str | None:
    df = doc.table
    assert df is not None
    for c in df.columns:
        col = df[c].astype(str)
        if col.is_unique and not _numeric(list(col)) and col.str.len().max() <= 40:
            return str(c)
    return None


def _excerpt(doc: LoadedDoc) -> str:
    if doc.table is not None:
        rows = doc.table.head(6).to_dict(orient="records")
        return f"columns: {list(doc.table.columns)}\n" + "\n".join(render_row(r) for r in rows)
    return " ".join(doc.text.split()[:EXCERPT_WORDS])


def _fallback_summary(doc: LoadedDoc) -> str:
    if doc.table is not None:
        return f"Table with {len(doc.table)} rows and columns {', '.join(map(str, doc.table.columns))}."
    sents = sentences(" ".join(doc.text.split()[:200]))
    return " ".join(sents[:2])[:400]


def profile_doc(doc: LoadedDoc, llm: LLMClient | None) -> DocProfile:
    p = DocProfile(file=doc.file, doc_type=doc.doc_type, size_bytes=doc.size_bytes, n_pages=doc.pages)  # type: ignore[arg-type]
    if doc.table is not None:
        df = doc.table
        p.n_rows = len(df)
        p.columns = [str(c) for c in df.columns]
        p.numeric_columns = [str(c) for c in df.columns if _numeric(list(df[c]))]
        p.id_column = _id_column(doc)
        p.n_words = sum(len(render_row(r).split()) for r in df.to_dict(orient="records"))
    else:
        p.n_words = len(doc.text.split())
        seen: list[str] = []
        for line in doc.text.splitlines():
            if line.strip() and is_heading(line):
                h = line.strip().lstrip("# ").strip()
                if h not in seen:
                    seen.append(h)
        p.headings = seen[:30]
    p.summary = _fallback_summary(doc)
    if llm is not None and (doc.text.strip() or doc.table is not None):
        try:
            out = llm.json("intake/summarize_doc", SummaryOut, max_tokens=150, file=doc.file,
                           doc_type=doc.doc_type, excerpt=_excerpt(doc))
            words = out.summary.split()
            if words:  # deterministic guard: cap length, keep fallback if the model returned nothing
                p.summary = " ".join(words[:MAX_SUMMARY_WORDS])
                p.summary_source = "llm"
        except LLMError:
            pass
    return p


def profile_corpus(docs_dir: Path, llm: LLMClient | None) -> tuple[CorpusProfile, list[LoadedDoc]]:
    docs, skipped = load_corpus(docs_dir)
    if not docs:
        raise ValueError(f"no supported documents (pdf/txt/md/csv) found in {docs_dir}")
    profiles = [profile_doc(d, llm) for d in docs]
    total = sum(p.n_words for p in profiles) or 1
    tab = sum(p.n_words for p in profiles if p.doc_type == "csv") / total
    kind = "tabular" if tab >= 0.7 else "prose" if tab <= 0.1 else "mixed"
    return CorpusProfile(docs_dir=str(docs_dir), docs=profiles, total_words=total, tabular_fraction=round(tab, 3),
                         kind=kind, skipped_files=skipped), docs  # type: ignore[arg-type]
