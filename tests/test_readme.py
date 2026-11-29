"""README stays honest: quoted scores match runs/*/report.md, paths exist, Mermaid is well-formed."""

from __future__ import annotations

import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_readme.py"


def test_readme_matches_repo() -> None:
    spec = importlib.util.spec_from_file_location("check_readme", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    text = mod.README.read_text()
    assert mod.check_scores(text) + mod.check_paths(text) + mod.check_mermaid(text) == []
