"""Load PDF / TXT / MD / CSV files into plain text or tables."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

SUPPORTED_SUFFIXES = {".pdf": "pdf", ".txt": "txt", ".md": "md", ".csv": "csv"}


@dataclass
class LoadedDoc:
    file: str
    doc_type: str
    text: str = ""  # prose text (pdf/txt/md)
    pages: int = 0
    table: pd.DataFrame | None = None
    size_bytes: int = 0
    warnings: list[str] = field(default_factory=list)


def list_doc_files(docs_dir: Path) -> tuple[list[Path], list[str]]:
    files, skipped = [], []
    for p in sorted(docs_dir.rglob("*")):
        if not p.is_file() or p.name.startswith("."):
            continue
        if p.suffix.lower() in SUPPORTED_SUFFIXES:
            files.append(p)
        else:
            skipped.append(str(p.relative_to(docs_dir)))
    return files, skipped


def load_doc(path: Path, docs_dir: Path) -> LoadedDoc:
    rel = str(path.relative_to(docs_dir))
    kind = SUPPORTED_SUFFIXES[path.suffix.lower()]
    doc = LoadedDoc(file=rel, doc_type=kind, size_bytes=path.stat().st_size)
    if kind == "pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        pages = []
        for page in reader.pages:
            try:
                pages.append(page.extract_text() or "")
            except Exception as exc:  # malformed page: keep going, log it
                doc.warnings.append(f"page extract failed: {exc}")
        doc.pages = len(reader.pages)
        doc.text = "\n".join(pages)
        if not doc.text.strip():
            doc.warnings.append("no extractable text (scanned PDF?)")
    elif kind in ("txt", "md"):
        doc.text = path.read_text(encoding="utf-8", errors="replace")
    else:
        try:
            df = pd.read_csv(path, dtype=str, keep_default_na=False)
        except UnicodeDecodeError:
            df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="latin-1")
        df.columns = [str(c).strip() for c in df.columns]
        doc.table = df
    return doc


def load_corpus(docs_dir: Path) -> tuple[list[LoadedDoc], list[str]]:
    files, skipped = list_doc_files(docs_dir)
    return [load_doc(p, docs_dir) for p in files], skipped
