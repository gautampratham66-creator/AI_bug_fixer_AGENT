"""
Bug Fixer: web front end.
Run from the folder that has agent.py, bug_tools.py and web_agent.py:
    python -m streamlit run streamlit_app.py
"""
import difflib
import html
import io
import os
import random
import tempfile
import uuid
import zipfile
from pathlib import Path

import streamlit as st

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

import bug_tools
import web_agent

SHARED_RUN_LIMIT = 10**9      # no limit: you are the only user
SKIP_DIRS = {".git", "node_modules", "__pycache__", "venv", ".venv", "dist", "build"}
MAX_FILES, MAX_MB = 500, 50

st.set_page_config(page_title="Bug Fixer", page_icon="🛠️", layout="wide")

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:wght@500;800&family=JetBrains+Mono:wght@400;600&display=swap');
html, body, [class*="css"] { font-family: 'Bricolage Grotesque', system-ui, sans-serif; }
code, pre, .mono { font-family: 'JetBrains Mono', monospace !important; }
.block-container { padding-top: 2rem; max-width: 1250px; }
.hero h1 { font-size: 3.1rem; font-weight: 800; letter-spacing: -0.03em; margin: 0; line-height: 1.05; }
.hero p { font-size: 1.1rem; opacity: .75; margin: .5rem 0 1.4rem; max-width: 34rem; }
.rail { display: flex; gap: 0; margin: 0 0 1.6rem; }
.rail div { flex: 1; padding: .7rem .9rem; border: 1.5px solid rgba(128,128,128,.3); border-right: none;
            font-weight: 600; opacity: .55; }
.rail div:first-child { border-radius: 12px 0 0 12px; }
.rail div:last-child { border-right: 1.5px solid rgba(128,128,128,.3); border-radius: 0 12px 12px 0; }
.rail div.done { background: rgba(31,138,91,.16); opacity: 1; border-color: rgba(31,138,91,.6); }
.rail div.active { background: rgba(47,91,234,.18); opacity: 1; border-color: #2f5bea; box-shadow: inset 0 -3px 0 #2f5bea; }
.rail div.active.wait { background: rgba(217,142,4,.2); border-color: #d98e04; box-shadow: inset 0 -3px 0 #d98e04; }
.card { border: 1.5px solid rgba(128,128,128,.28); border-radius: 14px; padding: 1.1rem 1.3rem; margin-bottom: 1rem;
        background: rgba(128,128,128,.06); }
.card.ask { border-color: #d98e04; background: rgba(217,142,4,.10); }
.card h3 { margin: 0 0 .3rem; font-size: 1.25rem; }
.tl { border-left: 2px solid rgba(128,128,128,.3); margin-left: .5rem; padding-left: 1.1rem; }
.tl .ev { position: relative; margin-bottom: .95rem; }
.tl .ev::before { content: ''; position: absolute; left: -1.5rem; top: .35rem; width: 11px; height: 11px;
                  border-radius: 50%; background: var(--dot, #2f5bea); }
.tl .ev b { display: block; font-size: .95rem; }
.tl .ev span { display: block; font-size: .78rem; opacity: .7; word-break: break-word; }
.empty { opacity: .6; padding: .6rem 0; }

/* ---------- solar system background ---------- */
.stApp { isolation: isolate; }
[data-testid="stAppViewContainer"], [data-testid="stMain"], [data-testid="stHeader"], .block-container { background: transparent !important; }
[data-testid="stSidebar"] { background: rgba(8,11,30,.72) !important; backdrop-filter: blur(10px); }
.card, .rail div { backdrop-filter: blur(8px); }
.card { background: rgba(14,19,48,.62); }
.space { position: fixed; inset: 0; z-index: -1; pointer-events: none; overflow: hidden;
         background: radial-gradient(ellipse at 70% 55%, #101a46 0%, #070b1f 45%, #03050f 100%); }
.stars { position: absolute; top: 0; left: 0; width: 1px; height: 1px; border-radius: 50%; animation: twinkle 6s ease-in-out infinite; }
.stars.b { width: 2px; height: 2px; animation-duration: 9s; animation-delay: -3s; }
.sys { position: absolute; left: 68%; top: 54%; width: 125vmin; height: 125vmin; margin: -62.5vmin 0 0 -62.5vmin;
       transform: rotateX(68deg) rotateZ(-18deg); transform-style: preserve-3d; }
.orb { position: absolute; border: 1px dashed rgba(150,175,255,.2); border-radius: 50%; animation: spin linear infinite; }
.o0 { width: 34%; height: 34%; top: 33%; left: 33%; animation-duration: 13s; }
.o1 { width: 54%; height: 54%; top: 23%; left: 23%; animation-duration: 21s; }
.o2 { width: 76%; height: 76%; top: 12%; left: 12%; animation-duration: 33s; }
.o3 { width: 98%; height: 98%; top: 1%;  left: 1%;  animation-duration: 48s; }
.pl { position: absolute; left: 50%; border-radius: 50%; opacity: .4; background: var(--c); transition: opacity .6s; }
.o0 .pl { --c: #4f8cff; width: 14px; height: 14px; top: -7px; margin-left: -7px; }
.o1 .pl { --c: #a78bfa; width: 18px; height: 18px; top: -9px; margin-left: -9px; }
.o2 .pl { --c: #ffb020; width: 16px; height: 16px; top: -8px; margin-left: -8px; }
.o3 .pl { --c: #34d399; width: 22px; height: 22px; top: -11px; margin-left: -11px; }
.pl.done { opacity: 1; box-shadow: 0 0 18px 6px var(--c); }
.pl.active { opacity: 1; animation: glow 1.6s ease-in-out infinite; }
.sun { position: absolute; left: 68%; top: 54%; width: 11vmin; height: 11vmin; margin: -5.5vmin 0 0 -5.5vmin; border-radius: 50%;
       background: radial-gradient(circle, #fff6c2 0%, #ffc233 38%, #ff7a18 72%, rgba(255,90,0,0) 100%);
       box-shadow: 0 0 70px 26px rgba(255,160,30,.42); animation: sunpulse 5s ease-in-out infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
@keyframes twinkle { 0%,100% { opacity: .9; } 50% { opacity: .35; } }
@keyframes glow { 0%,100% { box-shadow: 0 0 8px 2px var(--c); } 50% { box-shadow: 0 0 26px 10px var(--c); } }
@keyframes sunpulse { 0%,100% { transform: scale(1); } 50% { transform: scale(1.07); } }
@media (prefers-reduced-motion: reduce) { .orb, .sun, .stars, .pl.active { animation: none !important; } }
</style>
""", unsafe_allow_html=True)


# ---------------- helpers ----------------
def extract_zip(data: bytes) -> Path:
    zf = zipfile.ZipFile(io.BytesIO(data))
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES:
        raise ValueError(f"The zip has {len(infos)} files. The limit is {MAX_FILES}. Remove node_modules, venv and .git, then zip again.")
    if sum(i.file_size for i in infos) > MAX_MB * 1024 * 1024:
        raise ValueError(f"The project is larger than {MAX_MB} MB unzipped.")
    dest = Path(tempfile.mkdtemp(prefix="bugfixer_")).resolve()
    for info in infos:
        parts = Path(info.filename).parts
        if any(p in SKIP_DIRS for p in parts):
            continue
        target = (dest / info.filename).resolve()
        if ".." in parts or dest not in target.parents:
            raise ValueError("The zip contains an unsafe file path.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(zf.read(info))
    tops = list(dest.iterdir())
    if not tops:
        raise ValueError("No usable files were found in the zip.")
    return tops[0] if len(tops) == 1 and tops[0].is_dir() else dest


def make_demo() -> Path:
    d = Path(tempfile.mkdtemp(prefix="bugfixer_demo_")) / "demo_shop"
    d.mkdir(parents=True)
    (d / "config.py").write_text("DISCOUNT_PERCENT = 5\nTAX_PERCENT = 18\n", encoding="utf-8")
    (d / "checkout.py").write_text(
        "from config import DISCOUNT_PERCENT, TAX_PERCENT\n\n\n"
        "def total(price):\n    after = price - price * DISCOUNT_PERCENT / 100\n"
        "    return after + after * TAX_PERCENT / 100\n", encoding="utf-8")
    (d / "banner.py").write_text(
        'def banner():\n    return "Festival sale: get 5% off every order!"\n', encoding="utf-8")
    return d


def zip_project(folder: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.rglob("*")):
            if p.is_file() and not p.name.endswith(".bak") and not any(x in SKIP_DIRS for x in p.parts):
                z.write(p, p.relative_to(folder))
    return buf.getvalue()


def unified(old: str, new: str, name: str) -> str:
    return "\n".join(difflib.unified_diff(old.splitlines(), new.splitlines(),
                                          fromfile=f"{name} (before)", tofile=f"{name} (after)", lineterm=""))


STAGES = [("Search", {"read_bug_report", "search_code", "list_bug_files"}),
          ("Read", {"open_file"}),
          ("Approve", {"ask_permission", "ask_user"}),
          ("Fix", {"apply_fix"})]
DOTS = {"search_code": "#2f5bea", "list_bug_files": "#2f5bea", "read_bug_report": "#2f5bea",
        "open_file": "#7a5af8", "ask_permission": "#d98e04", "ask_user": "#d98e04",
        "apply_fix": "#1f8a5b", "give_up_and_restore": "#c8372d"}


def stage_classes(waiting: bool, finished: bool):
    seen = {e["tool"] for e in bug_tools.EVENTS}
    reached = [any(t in seen for t in tools) for _, tools in STAGES]
    last = max([i for i, r in enumerate(reached) if r], default=-1)
    if waiting:
        last = max(last, 2)
    out = []
    for i, (name, _) in enumerate(STAGES):
        if finished and reached[i]:
            out.append("done")
        elif waiting and name == "Approve":
            out.append("active wait")
        elif i < last:
            out.append("done")
        elif i == last and not finished:
            out.append("active")
        else:
            out.append("")
    return out


def rail(waiting: bool, finished: bool):
    classes = stage_classes(waiting, finished)
    cells = "".join(f'<div class="{c}">{name}</div>' for (name, _), c in zip(STAGES, classes))
    st.markdown(f'<div class="rail">{cells}</div>', unsafe_allow_html=True)


def star_shadows(n: int, seed: int) -> str:
    rnd = random.Random(seed)
    return ",".join(f"{rnd.randint(0, 100)}vw {rnd.randint(0, 100)}vh rgba(255,255,255,{rnd.choice([.5, .7, .9])})" for _ in range(n))


def space_background(waiting: bool, finished: bool):
    classes = stage_classes(waiting, finished)
    orbits = "".join(f'<div class="orb o{i}"><i class="pl {c}"></i></div>' for i, c in enumerate(classes))
    st.markdown(
        f'<div class="space">'
        f'<div class="stars" style="box-shadow:{star_shadows(140, 1)}"></div>'
        f'<div class="stars b" style="box-shadow:{star_shadows(45, 2)}"></div>'
        f'<div class="sys">{orbits}</div><div class="sun"></div></div>',
        unsafe_allow_html=True)


def timeline():
    if not bug_tools.EVENTS:
        st.markdown('<div class="empty">Nothing yet. The agent\'s steps appear here as it works.</div>', unsafe_allow_html=True)
        return
    rows = []
    for e in bug_tools.EVENTS:
        color = DOTS.get(e["tool"], "#888")
        rows.append(f'<div class="ev" style="--dot:{color}"><b>{html.escape(e["step"])}</b>'
                    f'<span class="mono">{html.escape(e["tool"])}({html.escape(e["args"][:70])})</span>'
                    f'<span>{html.escape(e["result"])}</span></div>')
    st.markdown(f'<div class="tl">{"".join(rows)}</div>', unsafe_allow_html=True)


# ---------------- state ----------------
S = st.session_state
S.setdefault("sid", str(uuid.uuid4()))
S.setdefault("stage", "idle")        # idle | waiting | done
S.setdefault("run", None)
S.setdefault("request", None)
S.setdefault("result", None)
S.setdefault("folder", None)

space_background(S.stage == "waiting", S.stage == "done")


def settle(out: dict):
    if out["status"] == "waiting":
        S.stage, S.request = "waiting", out["request"]
    else:
        S.stage, S.result = "done", out
        web_agent.release(S.sid)


def reset():
    web_agent.release(S.sid)
    S.stage, S.run, S.request, S.result, S.folder = "idle", None, None, None, None


def begin(folder: Path, bug: str, attempts: int, key: str, model: str):
    if not web_agent.claim(S.sid):
        st.error("Another session is using the agent right now. Wait a few minutes and try again.")
        return
    if not key:
        if not os.getenv("GROQ_API_KEY"):
            web_agent.release(S.sid)
            st.error("No API key found. Add GROQ_API_KEY=your_key to the .env file and restart the app.")
            return
        if not web_agent.shared_key_allowed(SHARED_RUN_LIMIT):
            web_agent.release(S.sid)
            st.error("The run limit was reached. Restart the app to reset it.")
            return
        web_agent.count_shared_run()
    try:
        with st.spinner("The agent is reading your code..."):
            S.run = web_agent.WebRun(key or None, model or None, folder, bug, attempts)
            S.folder = folder
            settle(S.run.start())
    except Exception as e:
        web_agent.release(S.sid)
        st.error(f"Could not start the run: {type(e).__name__}: {e}")
        return
    st.rerun()


# ---------------- sidebar ----------------
with st.sidebar:
    st.header("Settings")
    key = ""   # the key is read from GROQ_API_KEY in your .env file, never shown on the page
    model = st.text_input("Model", placeholder="default model")
    attempts = st.slider("Search attempts", 3, 20, 10, help="Small project: 5. Big project: 10 to 15.")
    st.divider()
    if S.stage != "idle":
        st.button("Start a new run", on_click=reset, use_container_width=True)
    st.caption("Every change needs your approval. Originals are restored if the agent gives up.")


# ---------------- main ----------------
left, right = st.columns([3, 2], gap="large")

with left:
    st.markdown('<div class="hero"><h1>Describe the bug.<br>Approve the fix.</h1>'
                '<p>An agent searches your project, finds the faulty lines and proposes the smallest change. '
                'Nothing is edited until you say yes.</p></div>', unsafe_allow_html=True)
    rail(S.stage == "waiting", S.stage == "done")

    if S.stage == "idle":
        source = st.radio("Project", ["Try the demo shop", "Upload a zip", "Folder on this computer"], horizontal=True)
        folder_in, zip_in = None, None
        if source == "Upload a zip":
            zip_in = st.file_uploader("Project zip", type=["zip"], help=f"Up to {MAX_FILES} files and {MAX_MB} MB. Leave out node_modules and venv.")
        elif source == "Folder on this computer":
            folder_in = st.text_input("Folder path", placeholder=r"C:\Users\User\my_project")
            st.caption("The agent edits files in this folder. Back it up first.")
        bug = st.text_area("What is wrong?", height=110,
                           value="The discount should be 10 percent, not 5." if source == "Try the demo shop" else "",
                           placeholder="Example: The total on the checkout page ignores the discount.")
        if st.button("Find and fix the bug", type="primary", use_container_width=True):
            try:
                if not bug.strip():
                    st.warning("Describe the bug first.")
                elif source == "Try the demo shop":
                    begin(make_demo(), bug.strip(), attempts, key, model)
                elif source == "Upload a zip":
                    if not zip_in:
                        st.warning("Upload a zip file first.")
                    else:
                        begin(extract_zip(zip_in.getvalue()), bug.strip(), attempts, key, model)
                else:
                    p = Path(folder_in or "")
                    if not p.is_dir():
                        st.warning("That folder does not exist. Check the path.")
                    else:
                        begin(p.resolve(), bug.strip(), attempts, key, model)
            except zipfile.BadZipFile:
                st.error("This is not a valid zip file. Right-click the project folder and choose Send to > Compressed (zipped) folder.")
            except ValueError as e:
                st.error(str(e))

    elif S.stage == "waiting":
        req = S.request
        web_agent.touch(S.sid)
        if req["kind"] == "permission":
            st.markdown(f'<div class="card ask"><h3>Approve this change?</h3>'
                        f'<span class="mono">{html.escape(req["path"])}</span><br>{html.escape(req["reason"])}</div>',
                        unsafe_allow_html=True)
            st.code(req["diff"], language="diff")
            c1, c2 = st.columns(2)
            answer = "y" if c1.button("Approve change", type="primary", use_container_width=True) else \
                     "n" if c2.button("Reject", use_container_width=True) else None
        else:
            st.markdown(f'<div class="card ask"><h3>The agent has a question</h3>{html.escape(req["question"])}</div>',
                        unsafe_allow_html=True)
            reply = st.text_input("Your answer", key="reply")
            answer = reply if st.button("Send answer", type="primary") and reply.strip() else None
        if answer is not None:
            try:
                with st.spinner("Continuing..."):
                    settle(S.run.resume(answer))
            except Exception as e:
                reset()
                st.error(f"The run stopped: {type(e).__name__}: {e}")
            st.rerun()

    else:
        out = S.result
        changes = out["changes"]
        cleaned = "\n".join(l for l in out["answer"].splitlines() if set(l.strip()) != {"="})
        (st.success if changes else st.warning)("Fixed." if changes else "No file was changed.")
        m1, m2, m3 = st.columns(3)
        m1.metric("Files changed", len(changes))
        m2.metric("Searches used", f'{bug_tools.STATE["attempts"]} / {bug_tools.STATE["max"]}')
        m3.metric("Agent steps", len(bug_tools.EVENTS))
        st.markdown(cleaned)
        for path, (before, after) in changes.items():
            with st.expander(f"Changes in {path}", expanded=True):
                st.code(unified(before, after, path), language="diff")
        if changes and S.folder:
            st.download_button("Download the fixed project", zip_project(Path(S.folder)),
                               file_name="fixed_project.zip", mime="application/zip", use_container_width=True)
        st.button("Fix another bug", on_click=reset, use_container_width=True)

with right:
    st.subheader("Agent activity")
    timeline()