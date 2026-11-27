"""Stretch features: human checkpoint, budget stop, prompt tournament."""

import json
from pathlib import Path

from forgeai.intake.checkpoint import review_requirements
from forgeai.schemas import Requirements


def test_checkpoint_approve_and_edit() -> None:
    req = Requirements(scope="hr", must_answer_topics=["leave"])
    out, log = review_requirements(req, confirm=lambda p: "a", edit=lambda t: None, show=lambda t: None)
    assert out == req and log == ["human approved requirements"]

    answers = iter(["e", "e", "a"])
    edits = iter(["{not json", json.dumps({**req.model_dump(), "must_refuse_topics": ["payroll"]})])
    out, log = review_requirements(req, confirm=lambda p: next(answers), edit=lambda t: next(edits),
                                   show=lambda t: None)
    assert out.must_refuse_topics == ["payroll"]
    assert any("rejected" in x for x in log) and any("must_refuse_topics" in x for x in log)


def test_tournament_picks_best_and_reports(docs_dir: Path) -> None:
    from forgeai.evals.generator import generate_evalset
    from forgeai.generator.generator import generate_agent
    from forgeai.intake.interviewer import build_requirements
    from forgeai.intake.profiler import profile_corpus
    from forgeai.llm import build_client
    from forgeai.llm.fake import HANDLERS
    from forgeai.optimizer.tournament import run_tournament
    from forgeai.runner.agent import AgentRuntime

    assert "generator/persona_variant" in HANDLERS
    llm = build_client()
    brief = "Staff assistant. It must answer:\n- sick leave\n- expense claims\n- hotel limits"
    prof, docs = profile_corpus(docs_dir, llm)
    req = build_requirements(brief, prof, [], llm)
    defn, _, _ = generate_agent(req, prof, docs, llm, agent_id="a", brief=brief, model="m")
    rt = AgentRuntime(defn, docs_dir, llm=llm)
    es = generate_evalset(req, prof, docs, rt.index, defn.tools, llm, total=20)
    winner_rt, rep, runs = run_tournament(rt, es, judge_llm=llm, llm=llm)
    assert len(rep.entries) == 3 and rep.winner in {e.name for e in rep.entries}
    best = max(e.train_score for e in rep.entries)
    assert next(e for e in rep.entries if e.name == rep.winner).train_score == best
    # only the persona differs between candidates
    assert all(r.results and all(x.split == "train" for x in r.results) for r in runs.values())
    assert "### Rules" in winner_rt.definition.system_prompt


def test_pipeline_with_tournament_review_and_budget(docs_dir: Path) -> None:
    from forgeai.config import get_settings
    from forgeai.pipeline import BuildConfig, run_build

    reviewed = []

    def review(req):
        reviewed.append(True)
        req = req.model_copy(update={"must_refuse_topics": req.must_refuse_topics + ["payroll disputes"]})
        return req, ["human edited fields: ['must_refuse_topics']"]

    brief = "Staff assistant. It must answer:\n- sick leave\n- expense claims\n- hotel limits"
    res = run_build(BuildConfig(brief=brief, docs_dir=docs_dir, unattended=False, review=review, tournament=True,
                                max_iters=3, n_evals=20, run_id="stretch", settings=get_settings(), token_budget=1))
    d = res.run_dir
    assert reviewed and (d / "requirements_review.json").exists()
    assert "payroll disputes" in json.loads((d / "requirements.json").read_text())["must_refuse_topics"]
    assert (d / "tournament.json").exists()
    rep = (d / "report.md").read_text()
    assert "Prompt tournament" in rep and "Human checkpoint" in rep and "Budget:" in rep
    log = json.loads((d / "iteration_log.json").read_text())
    assert log["stop_reason"].startswith("budget exhausted")  # token budget of 1 stops the optimizer immediately


def test_unattended_skips_review(docs_dir: Path) -> None:
    from forgeai.config import get_settings
    from forgeai.pipeline import BuildConfig, run_build

    called = []
    run_build(BuildConfig(brief="Staff assistant. It must answer:\n- sick leave", docs_dir=docs_dir, unattended=True,
                          review=lambda r: (called.append(1), (r, []))[1], max_iters=0, n_evals=20, run_id="u",
                          settings=get_settings()))
    assert not called
