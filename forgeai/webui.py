"""The ForgeAI Streamlit UI, shared by every way of serving it.

It talks ONLY to the ForgeAI HTTP API (never to forgeai internals) through ``make_client``:
  * ui/app.py                     -> httpx over the network to a uvicorn API (local, Docker)
  * deploy/streamlit-cloud/app.py -> an in-process ASGI client (forgeai.api.inprocess)
A ``server_key`` is used server-side and never sent to the browser. Without one the sidebar asks for it.
"""

from __future__ import annotations

import time
from typing import Callable

import httpx
import streamlit as st

RATE_LIMIT_HELP = ("The LLM provider's free-tier rate limit was hit. Per-minute limits clear within a minute; "
                   "the daily token quota can take up to 24 h. Try again later, or run ForgeAI locally with Ollama.")
MakeClient = Callable[[str], httpx.Client]


def setup_page() -> None:
    st.set_page_config(page_title="ForgeAI", page_icon="🛠️", layout="wide")


def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0%}"


def detail(r: httpx.Response) -> str:
    try:
        return str(r.json().get("detail"))
    except ValueError:
        return r.text[:300]


def show_error(r: httpx.Response) -> None:
    if r.status_code == 429:
        st.error(f"⏳ {detail(r)}")
        if "rate limit" in detail(r).lower():
            st.info(RATE_LIMIT_HELP)
    elif r.status_code == 502:
        st.error(f"LLM provider error: {detail(r)}")
    else:
        st.error(f"{r.status_code}: {detail(r)}")


def label(b: dict) -> str:
    return f"{b['status']:>9} · {b['build_id'] if b['build_id'].startswith('demo-') else b['run_id'] or b['build_id']}"


def render(make_client: MakeClient, *, server_key: str = "", api_label: str = "") -> None:
    st.title("ForgeAI: brief + documents → tested RAG agent")
    with st.sidebar:
        if server_key:
            api_key = server_key
            st.caption("API key: provided by the server")
        else:
            api_key = st.text_input("API key", type="password")
        if api_label:
            st.caption(f"API: {api_label}")

    def client() -> httpx.Client:
        return make_client(api_key)


    def server_config() -> dict | None:
        try:
            with client() as c:
                r = c.get("/config")
            return r.json() if r.status_code == 200 else None
        except httpx.HTTPError:
            return None


    cfg = server_config() if api_key else None
    if cfg:
        with st.sidebar:
            st.caption(f"LLM: {cfg['llm_backend']} · {cfg['model']}")
        if not cfg["llm_key_configured"]:
            st.warning("No LLM API key is configured on the server (GROQ_API_KEY), so chat and builds will fail.")
    elif api_key:
        st.warning(f"Cannot reach the ForgeAI API at {api_label} (or the API key is wrong).")

    tab_chat, tab_build, tab_status = st.tabs(["1 · Chat with an agent", "2 · Build a new agent", "3 · Builds & report"])


    def list_builds() -> list[dict]:
        if not api_key:
            return []
        try:
            with client() as c:
                r = c.get("/builds", params={"limit": 50})
        except httpx.HTTPError as exc:
            st.error(f"API unreachable: {exc}")
            return []
        if r.status_code != 200:
            show_error(r)
            return []
        return r.json()


    with tab_build:
        fast = bool(cfg and cfg["force_fast"])
        max_files = cfg["max_upload_files"] if cfg else 30
        max_mb = cfg["max_upload_mb"] if cfg else 10
        if fast:
            fp = cfg["fast_profile"]
            st.info(f"This server runs every build with the **fast profile**: {fp['n_evals']} eval cases and "
                    f"{fp['max_iters']} optimizer iteration on `{cfg['model']}`. A build takes several minutes and "
                    f"uses a large share of the free-tier token quota. Only one build runs at a time"
                    + (f", with at most {cfg['max_builds_per_day']} per day." if cfg["max_builds_per_day"] else "."))
        brief = st.text_area("Brief (one paragraph)", height=160)
        files = st.file_uploader(f"Documents (PDF / TXT / MD / CSV) · up to {max_files} files, {max_mb} MB each",
                                 type=["pdf", "txt", "md", "csv"], accept_multiple_files=True)
        files = files or []
        problems = []
        if len(files) > max_files:
            problems.append(f"Too many files: {len(files)} (max {max_files}).")
        problems += [f"{f.name} is {f.size / 1e6:.1f} MB (max {max_mb} MB)." for f in files if f.size > max_mb * 1024 * 1024]
        for p in problems:
            st.error(p)
        if fast:
            max_iters, n_evals = cfg["fast_profile"]["max_iters"], cfg["fast_profile"]["n_evals"]
        else:
            c1, c2 = st.columns(2)
            max_iters = c1.number_input("Max optimizer iterations", 0, 5, 3)
            n_evals = c2.number_input("Eval cases", 20, 60, 38)
        if st.button("Start build", type="primary", disabled=not (brief and files and api_key) or bool(problems)):
            with client() as c:
                r = c.post("/builds", data={"brief": brief, "max_iters": max_iters, "n_evals": n_evals},
                           files=[("files", (f.name, f.getvalue())) for f in files])
            if r.status_code == 202:
                st.session_state["build_id"] = r.json()["build_id"]
                st.success(f"Build queued: {r.json()['build_id']}. Follow it in the *Builds & report* tab.")
            else:
                show_error(r)

    with tab_status:
        builds = list_builds()
        ids = [b["build_id"] for b in builds]
        if not api_key:
            st.info("Enter the API key in the sidebar.")
        elif ids:
            default = ids.index(st.session_state["build_id"]) if st.session_state.get("build_id") in ids else 0
            bid = st.selectbox("Build", ids, index=default,
                               format_func=lambda i: next(label(b) for b in builds if b["build_id"] == i))
            b = next(x for x in builds if x["build_id"] == bid)
            st.write(f"**Status:** {b['status']} · **stage:** {b['stage']} · **model:** {b['model']}")
            if b["status"] in ("queued", "running"):
                st.info(f"Running stage: {b['stage']}")
                if st.button("Refresh"):
                    st.rerun()
            if b["error"]:
                if b["error"].startswith("RateLimitError"):
                    st.error("⏳ The build stopped because the LLM provider's rate limit was hit. " + RATE_LIMIT_HELP)
                    st.caption(b["error"])
                elif b["error"].startswith("ProviderConfigError"):
                    st.error("The LLM provider rejected the server's API key or model (check GROQ_API_KEY / "
                             "FORGEAI_MODEL in the Space settings).")
                    st.caption(b["error"])
                else:
                    st.error(b["error"])
            if b["scorecard"]:
                rows = []
                for name in ("baseline", "final"):
                    sc = b["scorecard"].get(name) or {}
                    rows.append({"": name, "overall": pct(sc.get("overall")),
                                 "train": pct(sc.get("by_split", {}).get("train")),
                                 "held-out test": pct(sc.get("by_split", {}).get("test")),
                                 **{k: pct(v) for k, v in sc.get("by_category", {}).items()}})
                st.table(rows)
                st.write(f"**Tools:** {', '.join(b['tools']) or 'none'} · **Flagged gaps:** "
                         f"{', '.join(b['flagged_gaps']) or 'none'}")
            if "report.md" in b["artifacts"]:
                with client() as c:
                    rep = c.get(f"/builds/{bid}/artifacts/report.md")
                with st.expander("report.md", expanded=True):
                    st.markdown(rep.text)
                name = st.selectbox("Other artifacts", b["artifacts"])
                with client() as c:
                    art = c.get(f"/builds/{bid}/artifacts/{name}")
                st.download_button(f"Download {name}", art.content, file_name=name)
        else:
            st.info("No builds yet.")

    with tab_chat:
        ready = [b for b in list_builds() if b["status"] == "succeeded"]
        ready.sort(key=lambda b: (not b["build_id"].startswith("demo-"), b["build_id"]))
        if not ready:
            st.info("No finished agents yet. Build one in the next tab.")
            bid = ""
        else:
            rids = [b["build_id"] for b in ready]
            default = rids.index(st.session_state["build_id"]) if st.session_state.get("build_id") in rids else 0
            bid = st.selectbox("Agent", rids, index=default,
                               format_func=lambda i: next(label(b) for b in ready if b["build_id"] == i))
            b = next(x for x in ready if x["build_id"] == bid)
            final = (b["scorecard"] or {}).get("final") or {}
            st.caption(f"Tools: {', '.join(b['tools']) or 'none'} · flagged gaps (refused): "
                       f"{', '.join(b['flagged_gaps']) or 'none'} · eval score when built: {pct(final.get('overall'))} "
                       f"· built with / serving: {b['model']}")
        q = st.text_input("Question")
        if st.button("Ask", disabled=not (bid and q and api_key)):
            t0 = time.time()
            with st.spinner("thinking…"), client() as c:
                r = c.post(f"/agents/{bid}/chat", json={"message": q})
            if r.status_code == 200:
                d = r.json()
                llm_failures = [n for n in d.get("notes", []) if n.startswith("LLM failure")]
                if llm_failures:  # the runner's safe fallback is a refusal; say plainly that the provider failed
                    st.error("The LLM provider call failed, so the agent fell back to a refusal. "
                             "Check the server's GROQ_API_KEY / model, or retry later.")
                    st.caption(llm_failures[0][:300])
                (st.warning if d["refused"] else st.success)(d["answer"])
                st.caption(f"{time.time() - t0:.1f}s · citations: "
                           + (", ".join(x["chunk_id"] for x in d["citations"]) or "none"))
                for tc in d["tool_calls"]:
                    st.code(f"{tc['tool']}({tc['args']}) -> {tc.get('error') or tc.get('result')}")
            else:
                show_error(r)
        st.divider()
        split = st.selectbox("Regression eval split", ["test", "train", "all"])
        st.caption("Re-runs the agent's frozen eval set and judges every case (one LLM call per case, or more).")
        if st.button("Run regression eval", disabled=not (bid and api_key)):
            with st.spinner("evaluating…"), client() as c:
                r = c.post(f"/agents/{bid}/eval", json={} if split == "all" else {"split": split})
            if r.status_code == 201:
                d = r.json()
                st.metric("overall", pct(d["scorecard"]["overall"]))
                st.dataframe(d["results"])
            else:
                show_error(r)
