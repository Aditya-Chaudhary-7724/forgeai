"""ForgeAI Streamlit UI. It talks ONLY to the FastAPI service (never to forgeai internals).

    FORGEAI_API_URL=http://localhost:8000 FORGEAI_API_KEY=... streamlit run ui/app.py
"""

from __future__ import annotations

import os
import time

import httpx
import streamlit as st

API = os.environ.get("FORGEAI_API_URL", "http://localhost:8000").rstrip("/")

st.set_page_config(page_title="ForgeAI", page_icon="🛠️", layout="wide")
st.title("ForgeAI: brief + documents → tested RAG agent")

with st.sidebar:
    api_key = st.text_input("API key", value=os.environ.get("FORGEAI_API_KEY", ""), type="password")
    st.caption(f"API: {API}")


def client() -> httpx.Client:
    return httpx.Client(base_url=API, headers={"Authorization": f"Bearer {api_key}"}, timeout=600)


def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0%}"


tab_build, tab_status, tab_chat = st.tabs(["1 · Build", "2 · Builds & report", "3 · Chat / eval"])

with tab_build:
    brief = st.text_area("Brief (one paragraph)", height=160)
    files = st.file_uploader("Documents (PDF / TXT / MD / CSV)", type=["pdf", "txt", "md", "csv"],
                             accept_multiple_files=True)
    c1, c2 = st.columns(2)
    max_iters = c1.number_input("Max optimizer iterations", 0, 5, 3)
    n_evals = c2.number_input("Eval cases", 20, 60, 24)
    if st.button("Start build", type="primary", disabled=not (brief and files and api_key)):
        with client() as c:
            r = c.post("/builds", data={"brief": brief, "max_iters": max_iters, "n_evals": n_evals},
                       files=[("files", (f.name, f.getvalue())) for f in files])
        if r.status_code == 202:
            st.session_state["build_id"] = r.json()["build_id"]
            st.success(f"Build queued: {r.json()['build_id']}. Follow it in the next tab.")
        else:
            st.error(f"{r.status_code}: {r.json().get('detail')}")

with tab_status:
    if not api_key:
        st.info("Enter the API key in the sidebar.")
    else:
        with client() as c:
            r = c.get("/builds")
        builds = r.json() if r.status_code == 200 else []
        if r.status_code != 200:
            st.error(f"{r.status_code}: {r.text}")
        ids = [b["build_id"] for b in builds]
        default = ids.index(st.session_state["build_id"]) if st.session_state.get("build_id") in ids else 0
        if ids:
            bid = st.selectbox("Build", ids, index=default,
                               format_func=lambda i: next(f"{b['status']:>9} · {b['run_id'] or i}" for b in builds
                                                          if b["build_id"] == i))
            b = next(x for x in builds if x["build_id"] == bid)
            st.write(f"**Status:** {b['status']} · **stage:** {b['stage']} · **model:** {b['model']}")
            if b["status"] in ("queued", "running"):
                st.info(f"Running stage: {b['stage']}")
                if st.button("Refresh"):
                    st.rerun()
            if b["error"]:
                st.error(b["error"])
            if b["scorecard"]:
                rows = []
                for label in ("baseline", "final"):
                    sc = b["scorecard"].get(label) or {}
                    rows.append({"": label, "overall": pct(sc.get("overall")),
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

with tab_chat:
    bid = st.text_input("Agent (build id)", value=st.session_state.get("build_id", ""))
    q = st.text_input("Question")
    if st.button("Ask", disabled=not (bid and q and api_key)):
        t0 = time.time()
        with client() as c:
            r = c.post(f"/agents/{bid}/chat", json={"message": q})
        if r.status_code == 200:
            d = r.json()
            (st.warning if d["refused"] else st.success)(d["answer"])
            st.caption(f"{time.time() - t0:.1f}s · citations: "
                       + (", ".join(x["chunk_id"] for x in d["citations"]) or "none"))
            for tc in d["tool_calls"]:
                st.code(f"{tc['tool']}({tc['args']}) -> {tc.get('error') or tc.get('result')}")
        else:
            st.error(f"{r.status_code}: {r.json().get('detail')}")
    st.divider()
    split = st.selectbox("Regression eval split", ["test", "train", "all"])
    if st.button("Run regression eval", disabled=not (bid and api_key)):
        with st.spinner("evaluating…"), client() as c:
            r = c.post(f"/agents/{bid}/eval", json={} if split == "all" else {"split": split})
        if r.status_code == 201:
            d = r.json()
            st.metric("overall", pct(d["scorecard"]["overall"]))
            st.dataframe(d["results"])
        else:
            st.error(f"{r.status_code}: {r.json().get('detail')}")
