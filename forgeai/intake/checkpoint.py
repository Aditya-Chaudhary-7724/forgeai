"""Human checkpoint (stretch): approve or edit requirements.json before the agent is generated.

Skipped with --unattended. Edits are re-validated by the Pydantic model, so a human typo can't break
the pipeline; invalid JSON re-opens the editor with the error shown.
"""

from __future__ import annotations

import json
from typing import Callable

from pydantic import ValidationError

from forgeai.schemas import Requirements

Editor = Callable[[str], str | None]  # text -> edited text (None = unchanged)
Confirm = Callable[[str], str]  # prompt -> "a" approve | "e" edit


def review_requirements(req: Requirements, *, confirm: Confirm, edit: Editor, show: Callable[[str], None],
                        max_rounds: int = 5) -> tuple[Requirements, list[str]]:
    log: list[str] = []
    for _ in range(max_rounds):
        text = json.dumps(req.model_dump(mode="json"), indent=2, ensure_ascii=False)
        show(text)
        choice = confirm("[a]pprove requirements or [e]dit them?").strip().lower()[:1]
        if choice != "e":
            log.append("human approved requirements")
            return req, log
        edited = edit(text)
        if edited is None or edited.strip() == text.strip():
            log.append("human opened editor without changes")
            continue
        try:
            new = Requirements.model_validate(json.loads(edited))
        except (json.JSONDecodeError, ValidationError) as exc:
            show(f"Invalid requirements, please fix: {exc}")
            log.append(f"human edit rejected: {str(exc)[:200]}")
            continue
        changed = [k for k in Requirements.model_fields if getattr(new, k) != getattr(req, k)]
        log.append(f"human edited fields: {changed}")
        req = new
    return req, log
