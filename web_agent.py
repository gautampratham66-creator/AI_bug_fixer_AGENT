"""
Web version of the agent. SAME tools, SAME LangGraph graph as the command line.
The only difference: a 'gate' node pauses the graph with interrupt() when the agent wants
permission or has a question. The Streamlit page shows buttons, then resumes the graph.
"""
import threading
import time
import uuid

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, interrupt

import bug_tools as bug_tools
from agent import build_graph, finish_run, hide_keys, make_llm
from bug_tools import STATE, restore_all, sorry_message

# ---------- only ONE visitor can run at a time (the tools keep their notes in module variables) ----------
LOCK_SECONDS = 600
_lock = threading.Lock()
_owner = {"sid": None, "ts": 0.0}


def claim(sid: str) -> bool:
    with _lock:
        now = time.time()
        if _owner["sid"] in (None, sid) or now - _owner["ts"] > LOCK_SECONDS:
            _owner.update(sid=sid, ts=now)
            return True
        return False


def release(sid: str):
    with _lock:
        if _owner["sid"] == sid:
            _owner.update(sid=None, ts=0.0)


def touch(sid: str):
    with _lock:
        if _owner["sid"] == sid:
            _owner["ts"] = time.time()


# ---------- limit for runs that use the owner's shared key ----------
SHARED = {"runs": 0}


def shared_key_allowed(limit: int) -> bool:
    return SHARED["runs"] < limit


def count_shared_run():
    SHARED["runs"] += 1


# ---------- the gate: asks the human BEFORE the tools node runs ----------
def gate_node(state):
    last = state["messages"][-1]
    for call in getattr(last, "tool_calls", None) or []:
        name, args = call["name"], call.get("args", {})
        if name == "ask_permission":
            path, old, new = args.get("path", ""), args.get("old_code", ""), args.get("new_code", "")
            ok, _ = bug_tools.validate_change(path, old)
            if not ok:
                continue                       # the tool itself will explain the problem to the LLM
            answer = interrupt({"kind": "permission", "path": path, "reason": args.get("reason", ""),
                                "diff": bug_tools.diff_text(old, new)})
            bug_tools.DECISIONS[(path, old, new)] = "y" if str(answer).strip().lower() == "y" else "n"
        elif name == "ask_user":
            question = args.get("question", "")
            answer = interrupt({"kind": "question", "question": question})
            bug_tools.ANSWERS[question] = str(answer)
    return {"messages": []}


def _text(content) -> str:
    if isinstance(content, list):
        return "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)
    return str(content)


class WebRun:
    """One bug-fixing run. start() runs until the agent needs you, resume() continues."""

    def __init__(self, api_key, model, folder, bug, max_attempts, llm=None):
        self.bug = bug
        self.config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 40}
        bug_tools.set_web_mode(True)
        bug_tools.start_run(str(folder), bug, max_attempts)
        self.llm = llm or make_llm(api_key=api_key, model=model)
        self.graph = build_graph(self.llm, human_gate=gate_node, checkpointer=InMemorySaver())
        self.changes = {}

    def start(self):
        return self._go({"messages": [HumanMessage(content=self.bug)]})

    def resume(self, value):
        return self._go(Command(resume=value))

    def _go(self, graph_input):
        try:
            result = self.graph.invoke(graph_input, self.config)
        except Exception as e:                     # never leave half-fixed code behind
            restored = restore_all()
            answer = sorry_message(f"the agent stopped with an error ({type(e).__name__}): {hide_keys(str(e))[:300]}", restored)
            return self._done(answer)

        pending = result.get("__interrupt__")
        if pending:
            return {"status": "waiting", "request": pending[0].value}
        answer, _auto = finish_run(_text(result["messages"][-1].content))
        return self._done(answer)

    def _done(self, answer):
        self.changes = self.changed_files()
        return {"status": "done", "answer": answer, "changes": self.changes}

    def changed_files(self):
        """{file: (original text, text now)} for every file that was changed in this run."""
        out = {}
        for path, original in STATE["originals"].items():
            try:
                now = (bug_tools.PROJECT_DIR / path).read_text(encoding="utf-8")
            except Exception:
                continue
            if now != original:
                out[path] = (original, now)
        return out
