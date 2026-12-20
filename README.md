# AI Bug-Fixer Agent

A LangGraph agent that finds faulty code inside a multi-file project, using a bug description written in plain English, and fixes **only those lines**. It asks for your permission before every change and restores the original files if it cannot fix the bug.

Example bug report: `Discount shows 5% but it should be 10%`

## How it works

```
START -> agent (LLM thinks) -> needs a tool? -> tools -> back to agent
                            -> done?         -> END
```

The LLM decides which tool to use, and the loop repeats until the bug is fixed or the agent gives up.

## Tools

| Tool | What it does |
|---|---|
| `read_bug_report` | Reads the bug description |
| `search_code` | Searches a keyword in every code file. If nothing is found, it suggests similar and related keywords |
| `list_bug_files` | Ranked list of files that may contain the bug |
| `open_file` | Shows a file with line numbers |
| `ask_user` | Asks you a question when the agent is unsure |
| `ask_permission` | Shows the exact before/after change and asks y/n |
| `apply_fix` | Replaces only the faulty snippet and explains why it was wrong |
| `give_up_and_restore` | Restores all changed files to the original and says sorry |

## Safety (enforced in code, not only in the prompt)

- A fix is **blocked** unless you approved that exact change.
- The agent can only touch files inside the project folder.
- A `.bak` backup is saved before the first change to a file.
- If the agent cannot fix the bug, or crashes, every changed file is restored to its original.
- Search budget per bug (default 10, you can change it each run) stops endless looping.
- Every step and tool call is printed live.

## Web app (Streamlit)

Same agent, same tools, but with a web page: paste your Groq key, pick the demo or upload a project zip,
describe the bug, and approve or deny every change with buttons. LangGraph pauses with `interrupt()`
while the page waits for you, then resumes.

```bash
pip install -r requirements.txt
python -m streamlit run app.py
```

Safety for a public demo: every visitor works on a private temp copy, zip uploads are size-limited and
checked for unsafe paths, only one visitor can run at a time, and the agent can never leave the project folder.

Deploy on Streamlit Community Cloud: push this folder to GitHub, create a new app, set the main file to `app.py`.
Optional secrets (see `.streamlit/secrets.toml.example`): `GROQ_API_KEY` for a limited shared demo key.

## Setup

```bash
pip install -r requirements.txt
export GROQ_API_KEY=your_key      # Windows: set GROQ_API_KEY=your_key
python agent.py
```

The agent asks for the project folder, the bug description (in English) and the max search attempts on every run. Try it on the included `demo_shop` project, which has a 5% discount bug in `config.py` and `banner.py`.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -v
```

The tests need no API key. They check search, file listing, permission, safe patching, restore, the attempt limit, that the demo shop total changes from 1121.0 to 1062.0, the safe zip upload, and the web pause/resume flow (with a scripted fake LLM).

## Project structure

```
agent.py       LangGraph graph + command-line loop
bug_tools.py   the tools
app.py         Streamlit web page
web_agent.py   the web gate (pause/resume) + one-visitor-at-a-time lock
workspace.py   safe temp copies and zip upload
demo_shop/     small project with a planted discount bug
tests/         pytest test cases for the tools
```

## Limitations

- It reads code but does **not run it or run tests**, so it cannot prove that a fix works.
- It needs a bug description. It does not find unknown bugs on its own.
- Quality depends on the LLM choosing the right tools and a precise code snippet.

## Next steps

- Run `pytest` after a fix and undo the fix if tests fail.
- Start from an error traceback instead of a text description.
