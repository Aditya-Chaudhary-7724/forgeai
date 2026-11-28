"""Small repository layer so the API and pipeline hooks never touch ORM details directly."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from forgeai.db.models import Build, ChangeLog, EvalResultRow, Iteration
from forgeai.schemas import EvalRun, IterationRecord


class Repository:
    def __init__(self, sf: sessionmaker[Session]) -> None:
        self.sf = sf

    def create_build(self, build_id: str, *, brief: str, docs_dir: str, model: str, options: dict[str, Any]) -> Build:
        with self.sf.begin() as s:
            b = Build(id=build_id, brief=brief, docs_dir=docs_dir, model=model, options=options, status="queued")
            s.add(b)
        return b

    def get_build(self, build_id: str) -> Build | None:
        with self.sf() as s:
            return s.get(Build, build_id)

    def list_builds(self, limit: int = 50) -> list[Build]:
        with self.sf() as s:
            return list(s.scalars(select(Build).order_by(Build.created_at.desc()).limit(limit)))

    def count_builds(self, *, since: datetime | None = None, statuses: tuple[str, ...] | None = None,
                     exclude_prefix: str | None = None) -> int:
        q = select(func.count()).select_from(Build)
        if since is not None:
            q = q.where(Build.created_at >= since)
        if statuses:
            q = q.where(Build.status.in_(statuses))
        if exclude_prefix:
            q = q.where(~Build.id.startswith(exclude_prefix))
        with self.sf() as s:
            return int(s.scalar(q) or 0)

    def update_build(self, build_id: str, **fields: Any) -> None:
        with self.sf.begin() as s:
            b = s.get(Build, build_id)
            if b is None:
                raise KeyError(build_id)
            for k, v in fields.items():
                setattr(b, k, v)

    def log(self, build_id: str, message: str, stage: str | None = None) -> None:
        with self.sf.begin() as s:
            s.add(ChangeLog(build_id=build_id, message=message[:4000], stage=stage))

    def add_iteration(self, build_id: str, rec: IterationRecord) -> None:
        with self.sf.begin() as s:
            s.add(Iteration(
                build_id=build_id, iteration=rec.iteration, target_class=rec.target_class,
                patch_kind=rec.patch.kind if rec.patch else None, rationale=rec.rationale,
                train_before=rec.score_before.train, test_before=rec.score_before.test,
                train_after=rec.score_after.train if rec.score_after else None,
                test_after=rec.score_after.test if rec.score_after else None, kept=rec.kept, diff=rec.diff))

    def add_eval_run(self, build_id: str, run: EvalRun) -> None:
        with self.sf.begin() as s:
            for r in run.results:
                s.add(EvalResultRow(
                    build_id=build_id, label=run.label, case_id=r.case_id, split=r.split, category=r.category,
                    passed=r.passed, failure_class=r.failure_class, decided_by=r.decided_by,
                    metrics={"fact_coverage": r.checks.fact_coverage, "groundedness": r.checks.groundedness,
                             "citation_score": r.checks.citation_score, "vetoes": r.checks.vetoes}))

    def iterations(self, build_id: str) -> list[Iteration]:
        with self.sf() as s:
            return list(s.scalars(select(Iteration).where(Iteration.build_id == build_id).order_by(Iteration.iteration)))

    def changes(self, build_id: str, limit: int = 200) -> list[ChangeLog]:
        with self.sf() as s:
            return list(s.scalars(select(ChangeLog).where(ChangeLog.build_id == build_id).order_by(ChangeLog.id)
                                  .limit(limit)))
