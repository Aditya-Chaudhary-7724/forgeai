"""Document profile + chunk models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DocType = Literal["pdf", "txt", "md", "csv"]


class DocProfile(BaseModel):
    file: str  # file name relative to the docs folder (also the citation "doc" id)
    doc_type: DocType
    size_bytes: int
    n_pages: int = 0
    n_words: int = 0
    n_rows: int = 0
    headings: list[str] = Field(default_factory=list)
    columns: list[str] = Field(default_factory=list)
    numeric_columns: list[str] = Field(default_factory=list)
    id_column: str | None = None
    summary: str = ""
    summary_source: Literal["llm", "fallback"] = "fallback"


class CorpusProfile(BaseModel):
    docs_dir: str
    docs: list[DocProfile]
    total_words: int
    tabular_fraction: float  # share of words that come from tabular files
    kind: Literal["prose", "tabular", "mixed"]
    skipped_files: list[str] = Field(default_factory=list)

    def doc(self, name: str) -> DocProfile | None:
        return next((d for d in self.docs if d.file == name), None)

    def brief_text(self, max_headings: int = 12) -> str:
        """Compact, prompt-friendly description of the corpus."""
        lines = []
        for d in self.docs:
            line = f"- {d.file} ({d.doc_type}, {d.n_words} words"
            if d.doc_type == "csv":
                line += f", {d.n_rows} rows, columns: {', '.join(d.columns)}"
            line += ")"
            if d.headings:
                line += "\n  headings: " + "; ".join(d.headings[:max_headings])
            if d.summary:
                line += f"\n  summary: {d.summary}"
            lines.append(line)
        return "\n".join(lines)


class Chunk(BaseModel):
    id: str  # "<doc>#<n>"
    doc: str
    section: str = ""
    kind: Literal["prose", "table"] = "prose"
    text: str
