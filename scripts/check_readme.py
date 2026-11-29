"""Audit README.md against the repo: quoted scores vs runs/*/report.md, paths, test count, mermaid syntax.

    python scripts/check_readme.py [--pytest]      # --pytest also runs the suite and checks the quoted count

Exits non-zero and lists every mismatch. Scores are compared as strings, exactly as report.md prints them.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
README = REPO / "README.md"
DEMOS = {"ship_spares": "procurement", "hr_policy": "hr-policy", "community_garden": "greenfield"}
TIMING_ORDER = ["ship_spares", "hr_policy", "community_garden"]  # column order of the timings table


def report_rows(run_group: Path, demo: str) -> dict[str, list[str]]:
    run = next(p for p in run_group.iterdir() if p.is_dir() and DEMOS[demo] in p.name)
    rows = {}
    for line in (run / "report.md").read_text().splitlines():
        m = re.match(r"\| (baseline|final) \(v\d+\) \|(.*)\|$", line)
        if m:
            rows[m.group(1)] = [c.strip() for c in m.group(2).split("|")]  # overall, train, held-out, ...
    return rows


def _pct(cell: str) -> str:
    return cell.split(" ")[0]


def table_rows(text: str, heading: str) -> dict[str, list[str]]:
    sec = text.split(heading, 1)[1]
    out = {}
    for line in sec.splitlines()[1:]:
        if line.startswith("#"):
            break
        m = re.match(r"\| `(\w+)`", line)
        if m:
            out[m.group(1)] = [c.strip() for c in line.strip("|").split("|")]
    return out


def check_scores(text: str) -> list[str]:
    errs = []
    head = table_rows(text, "### Headline: leak-free runs")
    for demo in DEMOS:
        rep = report_rows(REPO / "runs" / "fast_profile_7b", demo)
        row = head[demo]
        want = {"baseline": _pct(rep["baseline"][0]), "final": rep["final"][0], "held-out": rep["final"][2]}
        got = {"baseline": row[3], "final": row[4].replace("**", ""), "held-out": row[5]}
        for k in want:
            if want[k] != got[k]:
                errs.append(f"headline {demo} {k}: README {got[k]!r} != report {want[k]!r}")
    full = table_rows(text, "### Full builds")
    for demo in DEMOS:
        rep = report_rows(REPO / "runs", demo)
        row = full[demo]
        n = lambda c: re.search(r"\(n=\d+\)", c).group(0)  # noqa: E731
        want = {"baseline": f"{_pct(rep['baseline'][0])} {n(rep['baseline'][0])}", "final": _pct(rep["final"][0]),
                "held-out": f"{_pct(rep['final'][2])} {n(rep['final'][2])}"}
        got = {"baseline": row[1], "final": row[2], "held-out": row[3]}
        for k in want:
            if want[k] != got[k]:
                errs.append(f"full {demo} {k}: README {got[k]!r} != report {want[k]!r}")
    for group, label in (("fast_profile_7b", "`--fast --model qwen2.5:7b`"), ("fast_profile", "`--fast` (3B")):
        line = next(ln for ln in text.splitlines() if ln.startswith(f"| {label}"))
        quoted = re.search(r"(\d+) / (\d+) / (\d+)%", line).groups()
        actual = tuple(_pct(report_rows(REPO / "runs" / group, d)["final"][0]).split(".")[0] for d in TIMING_ORDER)
        if quoted != actual:
            errs.append(f"timings {group}: README {quoted} != reports {actual}")
    return errs


PATH_RE = re.compile(r"`([\w./-]+/[\w./-]*|[\w-]+\.(?:md|py|yml|yaml|txt|toml|json|sh))`|\]\(((?!http|#)[^)]+)\)")


MODEL_IDS = {"BAAI/bge-small-en-v1.5", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"}


def _written_by_code(name: str) -> bool:
    return any(f'"{name}"' in f.read_text() for f in (REPO / "forgeai").rglob("*.py"))


def check_paths(text: str) -> list[str]:
    errs = []
    for m in PATH_RE.finditer(text):
        p = (m.group(1) or m.group(2)).split("#")[0].split("::")[0].rstrip("/")
        if not p or "<" in p or p.startswith(("http", "runs/<")) or "*" in p:
            continue
        if p in {"eval_results_*.json"} or "/" not in p and not (REPO / p).exists():
            # bare artifact names (report.md, evalset.json) live inside run folders
            if any(REPO.glob(f"runs/**/{p}")) or any(REPO.glob(f"**/{p}")):
                continue
        if p in MODEL_IDS or (p.endswith(".json") and "/" not in p and _written_by_code(p)):
            continue  # a model id, or an optional artifact (e.g. --tournament) the committed runs don't have
        if not (REPO / p).exists() and not any(REPO.glob(f"runs/**/{p}")):
            errs.append(f"path not found: {p}")
    return sorted(set(errs))


def check_mermaid(text: str) -> list[str]:
    errs = []
    for block in re.findall(r"```mermaid\n(.*?)```", text, re.S):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        if not re.match(r"(flowchart|graph) (LR|RL|TB|TD|BT)$", lines[0].strip()):
            errs.append(f"mermaid: bad header {lines[0]!r}")
        depth = 0
        for ln in lines[1:]:
            s = ln.strip()
            depth += s.startswith("subgraph ") - (s == "end")
            for opener, closer in ("[]", "{}", "()"):
                if s.count(opener) != s.count(closer):
                    errs.append(f"mermaid: unbalanced {opener}{closer}: {s!r}")
        if depth:
            errs.append("mermaid: unbalanced subgraph/end")
    return errs


def check_test_count(text: str) -> list[str]:
    out = subprocess.run([sys.executable, "-m", "pytest", "--co", "-q"], cwd=REPO, capture_output=True, text=True)
    n = sum(int(m.group(1)) for m in re.finditer(r"^tests/\S+: (\d+)$", out.stdout, re.M))
    quoted = re.findall(r"(\d+) offline tests", text)
    return [] if quoted and all(int(q) == n for q in quoted) else [f"test count: README {quoted} != collected {n}"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pytest", action="store_true")
    args = ap.parse_args()
    text = README.read_text()
    errs = check_scores(text) + check_paths(text) + check_mermaid(text)
    if args.pytest:
        errs += check_test_count(text)
    print("\n".join(errs) or "README OK")
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
