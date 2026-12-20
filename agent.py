"""
Bug-Fixer Agent (LangGraph)

Install : pip install langgraph langchain-groq langchain-core
Run     : set GROQ_API_KEY, then  python agent.py
The agent asks you for the project folder and the bug (in English) on EVERY run.
The web version (Streamlit) lives in app.py and uses the same graph.
"""
import os
import re
from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.messages import SystemMessage, HumanMessage
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition

import bug_tools
from bug_tools import ALL_TOOLS, DEFAULT_MAX_ATTEMPTS, MAXA, STATE, restore_all, sorry_message, apply_pending

# Groq retires models from time to time. Change the model WITHOUT editing code:
#   $env:GROQ_MODEL="another-model-name"
DEFAULT_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
MODEL_NAME = DEFAULT_MODEL


def build_prompt() -> str:
    n = MAXA()
    return f"""You are a senior engineer who fixes ONE specific bug in a big codebase.
You have only {n} search attempts (search_code + list_bug_files each count as one).
Follow these steps:
1. read_bug_report to understand the problem.
2. list_bug_files with several keywords (e.g. 'discount, offer, percent') to see which files are related.
3. search_code for exact lines. If nothing is found, use the extra information in the result
   (similar words, related words) to try a better keyword.
4. open_file on the related files. Read carefully. Find ALL places linked to the bug
   (the real value in config AND any text shown to users).
5. If you are unsure about anything (which value is correct, which file), call ask_user. Never guess.
6. For every place to change call ask_permission with a SMALL exact old_code snippet.
7. Only if permission is granted call apply_fix with the same old_code/new_code and a clear explanation.
8. If permission is denied, leave the code untouched.
If the {n} attempts are over, stop searching, tell the user what you found and ask for a hint.
If you still CANNOT fix the bug (not found, too unsure, or a fix you made looks wrong),
call give_up_and_restore. It puts the original code back and says sorry to the user.
If the user says NO to a permission, just leave that code as it is (no restore needed).
Change the minimum lines only. Never rewrite a whole file."""


class State(TypedDict):
    messages: Annotated[list, add_messages]


def make_llm(api_key=None, model=None):
    """The LLM with our tools attached. api_key=None -> reads GROQ_API_KEY from the environment."""
    kwargs = {"model": model or DEFAULT_MODEL, "temperature": 0}
    if api_key:
        kwargs["api_key"] = api_key
    return ChatGroq(**kwargs).bind_tools(ALL_TOOLS)


def build_graph(llm, human_gate=None, checkpointer=None):
    """
    START -> agent -> (tools -> agent)* -> END                       (command line)
    START -> agent -> gate -> tools -> agent ... -> END              (web: the gate pauses for buttons)
    """
    def agent_node(state: State):
        print("\n[AGENT] LLM is thinking about the next step...")
        reply = llm.invoke([SystemMessage(content=build_prompt())] + state["messages"])
        if not reply.tool_calls:
            print("[AGENT] No more tools needed -> writing the final answer")
        return {"messages": [reply]}

    builder = StateGraph(State)
    builder.add_node("agent", agent_node)
    builder.add_node("tools", ToolNode(ALL_TOOLS))
    builder.add_edge(START, "agent")
    if human_gate is None:
        builder.add_conditional_edges("agent", tools_condition)
    else:
        builder.add_node("gate", human_gate)
        builder.add_conditional_edges("agent", tools_condition, {"tools": "gate", END: END})
        builder.add_edge("gate", "tools")
    builder.add_edge("tools", "agent")
    return builder.compile(checkpointer=checkpointer)


def hide_keys(text: str) -> str:
    return re.sub(r"gsk_[A-Za-z0-9]+", "gsk_***", text)


def finish_run(answer: str):
    """After the graph ends: apply approved-but-forgotten fixes, and say sorry if nothing was fixed."""
    auto = []
    if not STATE["gave_up"]:                       # LLM forgot to apply something you approved? do it now
        auto = apply_pending()
    if STATE["fixes"] == 0 and not STATE["gave_up"] and not STATE["denied"]:
        answer += sorry_message("I could not find a place to fix.", [])
    return answer, auto


# ---------- STEP 1: take the query and give it to the LLM ----------
def run_agent(query: str, folder: str, max_attempts: int = DEFAULT_MAX_ATTEMPTS) -> str:
    bug_tools.set_web_mode(False)
    bug_tools.start_run(folder, query, max_attempts)            # reset memory for this new bug
    print(f"\n>>> STEP 1 - Sending your bug to the LLM (model: {MODEL_NAME}, project: {folder}, max search attempts: {max_attempts})")
    try:
        graph = build_graph(make_llm())
        result = graph.invoke({"messages": [HumanMessage(content=query)]},
                              config={"recursion_limit": 40})
    except Exception as e:                         # crash / too many steps -> never leave half-fixed code
        restored = restore_all()
        return sorry_message(f"the agent stopped with an error ({type(e).__name__}): {hide_keys(str(e))[:300]}", restored)

    answer, auto = finish_run(result["messages"][-1].content)
    for msg in auto:
        print("\n>>> AUTO - Applying a change you approved earlier\n    " + msg.splitlines()[0])
    return answer


def main():
    print("=== Bug-Fixer Agent ===")
    folder = "demo_shop"
    attempts = DEFAULT_MAX_ATTEMPTS
    while True:                                    # asks again after every bug
        entered = input(f"\nProject folder [{folder}] (press Enter to use it): ").strip()
        candidate = entered or folder
        if not Path(candidate).is_dir():
            print(f"'{candidate}' is not a folder here. Type a folder name like demo_shop. Try again.")
            continue
        folder = candidate                         # remember it ONLY if it is a real folder
        bug = input("Describe the bug in English (press Enter alone to quit): ").strip()
        if not bug:
            print("Bye!")
            break
        raw = input(f"Max search attempts [{attempts}] (5 = small project, 10-15 = big code): ").strip()
        attempts = int(raw) if raw.isdigit() and int(raw) > 0 else attempts
        answer = run_agent(bug, folder, attempts)
        print("\n" + "=" * 55 + "\nFINAL ANSWER:\n" + answer + "\n" + "=" * 55)


if __name__ == "__main__":
    main()
