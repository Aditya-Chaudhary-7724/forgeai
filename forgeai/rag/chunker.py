"""Section-aware chunking for prose and row-packing for tables.

Chunk ids are deterministic (``<file>#<n>``) for a given set of params, so
traces and citations are reproducible.
"""

from __future__ import annotations

import re

from forgeai.rag.loaders import LoadedDoc
from forgeai.schemas import Chunk, RetrievalConfig

_NUMBERED_RE = re.compile(r"^(\d+(\.\d+)*\.?|[A-Z]\.|section\s+\d+|article\s+\d+|part\s+[ivx\d]+)\s+\S", re.I)


def is_heading(line: str) -> bool:
    s = line.strip()
    if s.startswith("#"):
        return True
    if not (3 <= len(s) <= 80) or s.endswith((".", ",", ";", ":")) and not _NUMBERED_RE.match(s):
        return False
    if s.endswith((",", ";")):
        return False
    words = s.split()
    if len(words) > 10:
        return False
    if _NUMBERED_RE.match(s) and not s.endswith("."):
        return True
    if s.isupper() and any(c.isalpha() for c in s):
        return True
    alpha = [w for w in words if w[0].isalpha()]
    caps = [w for w in alpha if w[0].isupper() or w.lower() in {"and", "of", "the", "for", "to", "in", "&"}]
    return len(words) <= 8 and bool(alpha) and len(caps) == len(alpha) and not s.endswith(".")


def split_sections(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, list[str]]] = [("", [])]
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if is_heading(line):
            sections.append((line.lstrip("# ").strip(), []))
        else:
            sections[-1][1].append(line)
    out = [(h, " ".join(body)) for h, body in sections if body or h]
    # merge tiny sections forward so we don't create near-empty chunks
    merged: list[tuple[str, str]] = []
    carry_h, carry_t = "", ""
    for h, t in out:
        if carry_t or carry_h:
            h = f"{carry_h} / {h}".strip(" /") if carry_h else h
            t = f"{carry_t} {t}".strip()
            carry_h, carry_t = "", ""
        if len(t.split()) < 25:
            carry_h, carry_t = h, t
            continue
        merged.append((h, t))
    if carry_t or carry_h:
        if merged:
            ph, pt = merged[-1]
            merged[-1] = (ph, f"{pt} {carry_h} {carry_t}".strip())
        else:
            merged.append((carry_h, carry_t))
    return merged


def chunk_prose(doc: LoadedDoc, size: int, overlap: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    step = max(1, size - overlap)
    for heading, body in split_sections(doc.text):
        words = body.split()
        if not words:
            continue
        for start in range(0, len(words), step):
            window = words[start : start + size]
            if len(window) < 15 and start > 0:
                break  # tail fully covered by the overlap of the previous window
            header = f"[{doc.file}" + (f" > {heading}" if heading else "") + "]"
            chunks.append(Chunk(id=f"{doc.file}#{len(chunks)}", doc=doc.file, section=heading,
                                kind="prose", text=f"{header}\n{' '.join(window)}"))
            if start + size >= len(words):
                break
    return chunks


def render_row(row: dict[str, str]) -> str:
    return " | ".join(f"{k}: {v}" for k, v in row.items() if str(v).strip() != "")


def chunk_table(doc: LoadedDoc, rows_per_chunk: int) -> list[Chunk]:
    assert doc.table is not None
    records = doc.table.to_dict(orient="records")
    chunks: list[Chunk] = []
    for start in range(0, len(records), rows_per_chunk):
        group = records[start : start + rows_per_chunk]
        lines = [render_row({str(k): str(v) for k, v in r.items()}) for r in group]
        header = f"[{doc.file} rows {start + 1}-{start + len(group)}]"
        chunks.append(Chunk(id=f"{doc.file}#{len(chunks)}", doc=doc.file, section=f"rows {start + 1}-{start + len(group)}",
                            kind="table", text=header + "\n" + "\n".join(lines)))
    return chunks


def chunk_corpus(docs: list[LoadedDoc], cfg: RetrievalConfig) -> list[Chunk]:
    out: list[Chunk] = []
    for d in docs:
        if d.table is not None:
            out.extend(chunk_table(d, cfg.table_rows_per_chunk))
        elif d.text.strip():
            out.extend(chunk_prose(d, cfg.chunk_size, min(cfg.chunk_overlap, cfg.chunk_size // 2)))
    return out
