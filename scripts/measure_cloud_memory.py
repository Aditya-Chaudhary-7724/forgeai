"""Peak-memory check for the Streamlit Cloud profile (lightweight venv). Run under /usr/bin/time -l:

    python3.12 -m venv /tmp/lite && /tmp/lite/bin/pip install -r deploy/streamlit-cloud/requirements.txt ollama
    FORGEAI_LLM_BACKEND=ollama FORGEAI_MODEL=qwen2.5:3b FORGEAI_DATA_DIR=/tmp/forgeai-mem FORGEAI_LLM_CACHE=0 \
        /usr/bin/time -l /tmp/lite/bin/python scripts/measure_cloud_memory.py

Boots the real Cloud entrypoint via AppTest, chats once per demo agent, then runs a full forced-fast build
in the same process through the in-process API (a second InProcessAPI on the same DB, so this slightly
over-estimates) and chats with the new agent. RSS is sampled every 0.5 s.
"""
import glob, os, threading, time
from streamlit.testing.v1 import AppTest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
peak = {"rss": 0.0}
def rss_mb() -> float:
    return int(os.popen(f"ps -o rss= -p {os.getpid()}").read().strip()) / 1024
def sampler() -> None:
    while True:
        peak["rss"] = max(peak["rss"], rss_mb()); time.sleep(0.5)
threading.Thread(target=sampler, daemon=True).start()
def mark(label: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {label}: rss={rss_mb():.0f} MB  peak={peak['rss']:.0f} MB", flush=True)

mark("python + streamlit imported")
at = AppTest.from_file(f"{REPO}/deploy/streamlit-cloud/app.py", default_timeout=600).run()
assert not at.exception, at.exception
mark("booted: 3 demo agents seeded + indexes preloaded")
questions = {"demo-hr-policy": "How many days of annual leave do I get?",
             "demo-ship-spares": "Which supplier offers a volume discount and how much is it?",
             "demo-garden": "When are the community gardens open?"}
for bid, q in questions.items():
    [s for s in at.selectbox if s.label == "Agent"][0].set_value(bid)
    [t for t in at.text_input if t.label == "Question"][0].set_value(q)
    at.run()
    [b for b in at.button if b.label == "Ask"][0].click().run()
    out = [x.value for x in list(at.success) + list(at.warning)] + [e.value for e in at.error]
    print(f"   {bid}: {out[-1][:110] if out else '?'}", flush=True)
mark("after 3 chats")

from forgeai.api.inprocess import InProcessAPI
api = InProcessAPI()
files = [("files", (os.path.basename(p), open(p, "rb").read())) for p in sorted(glob.glob(f"{REPO}/demos/hr_policy/docs/*"))[:5]]
with api.client() as c:
    r = c.post("/builds", data={"brief": open(f"{REPO}/demos/hr_policy/brief.txt").read()}, files=files)
    print("   build", r.status_code, r.json(), flush=True)
    bid = r.json()["build_id"]; t0 = time.time(); last = ""
    while True:
        b = c.get(f"/builds/{bid}").json()
        if b["stage"] != last:
            last = b["stage"]; mark(f"build stage {last}")
        if b["status"] in ("succeeded", "failed"):
            break
        time.sleep(2)
    print(f"   build {b['status']} in {time.time()-t0:.0f}s error={b['error']} final={b['scorecard'] and b['scorecard']['final']['overall']}", flush=True)
    if b["status"] == "succeeded":
        r = c.post(f"/agents/{bid}/chat", json={"message": "How many days of annual leave do I get?"})
        print("   new agent:", r.status_code, r.json().get("answer", "")[:100], flush=True)
mark("done")
print(f"PEAK_RSS_MB={peak['rss']:.0f}")
