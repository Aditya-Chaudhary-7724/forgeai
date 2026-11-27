"""Query a CSV file from the agent's document folder.

Designed for small models: accepts exact column filters, a free-text query, or
both; column names are matched case/space-insensitively.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd

from forgeai.textutil import tokens
from forgeai.tools.base import Tool, ToolContext, ToolError

MAX_ROWS = 20


def _norm_col(c: str) -> str:
    return re.sub(r"[^a-z0-9]", "", c.lower())


def _csv_files(docs_dir: Path) -> list[Path]:
    return sorted(p for p in docs_dir.rglob("*.csv") if p.is_file())


def _resolve_file(name: str | None, docs_dir: Path) -> Path:
    files = _csv_files(docs_dir)
    if not files:
        raise ToolError("no CSV files are available")
    if not name:
        if len(files) == 1:
            return files[0]
        raise ToolError(f"specify 'file'; available: {[f.name for f in files]}")
    for f in files:
        if f.name.lower() == Path(name).name.lower() or f.stem.lower() == Path(name).stem.lower():
            return f
    raise ToolError(f"unknown file '{name}'; available: {[f.name for f in files]}")


def _run(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    path = _resolve_file(args.get("file"), ctx.docs_dir)
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    colmap = {_norm_col(c): c for c in df.columns}
    mask = pd.Series(True, index=df.index)

    filters = args.get("filters") or {}
    if isinstance(filters, list):  # tolerate [{"column":..,"value":..}]
        filters = {str(f.get("column")): f.get("value") for f in filters if isinstance(f, dict)}
    if not isinstance(filters, dict):
        raise ToolError("filters must be an object {column: value}")
    for col, val in filters.items():
        real = colmap.get(_norm_col(str(col)))
        if real is None:
            raise ToolError(f"unknown column '{col}'; columns: {list(df.columns)}")
        v = str(val).strip().lower()
        series = df[real].str.strip().str.lower()
        exact = series == v
        mask &= exact if exact.any() else series.str.contains(re.escape(v), na=False)

    sub = df[mask]
    query = str(args.get("query") or "").strip()
    if query:
        q = set(tokens(query, drop_stopwords=True))
        if q:
            joined = sub.astype(str).agg(" ".join, axis=1)
            score = joined.map(lambda s: len(q & set(tokens(s))))
            sub = sub[score > 0].assign(_s=score[score > 0]).sort_values("_s", ascending=False).drop(columns="_s")

    cols = args.get("columns")
    if cols:
        real_cols = [colmap[_norm_col(c)] for c in cols if _norm_col(c) in colmap]
        if real_cols:
            sub = sub[real_cols]
    limit = max(1, min(int(args.get("limit") or 10), MAX_ROWS))
    return {"file": path.name, "matched": int(len(sub)), "rows": sub.head(limit).to_dict(orient="records"),
            "truncated": bool(len(sub) > limit)}


TOOL = Tool(
    name="csv_lookup",
    description="Look up rows in a CSV table from the documents. Use 'filters' for exact column matches "
                "(e.g. an ID) and/or 'query' for keyword search. Returns matching rows as JSON.",
    args_schema={
        "type": "object",
        "properties": {
            "file": {"type": "string"},
            "filters": {"type": "object"},
            "query": {"type": "string"},
            "columns": {"type": "array"},
            "limit": {"type": "integer"},
        },
        "additionalProperties": False,
    },
    capability_tags=("tabular_lookup",),
    fn=_run,
    example_args={"file": "table.csv", "filters": {"id": "A-100"}},
)
