"""
Tools for the Bug-Fixer agent.
Each tool = normal Python function + @tool (LLM reads the docstring) + @logged (prints the step).
"""
import re
import difflib
import functools
from pathlib import Path
from langchain_core.tools import tool

DEFAULT_MAX_ATTEMPTS = 10   # default max search attempts per bug (good for big code)

SKIP_DIRS = {".git", "node_modules", "__pycache__", "venv", ".venv", "dist", "build"}
CODE_EXT = {".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".html", ".css", ".php", ".json"}

# Words that mean almost the same thing -> helps when the first keyword finds nothing
RELATED_WORDS = {
    "discount": ["offer", "coupon", "sale", "percent", "off", "promo", "rebate"],
    "tax": ["gst", "vat", "duty", "percent"],
    "price": ["cost", "amount", "total", "rate", "mrp"],
    "shipping": ["delivery", "freight", "courier"],
    "login": ["auth", "signin", "password", "session", "token"],
    "total": ["sum", "amount", "price", "subtotal"],
}

# ----- small shared memory for one run -----
PROJECT_DIR = Path("demo_shop").resolve()
BUG_REPORT = {"text": ""}
APPROVAL = {}      # approved changes: (path, old_code, new_code) -> reason
STATE = {"attempts": 0, "max": DEFAULT_MAX_ATTEMPTS,
         "originals": {}, "fixes": 0, "gave_up": False, "denied": False}


# ----- web (Streamlit) mode: answers come from buttons instead of input() -----
WEB = {"on": False}
DECISIONS = {}     # (path, old_code, new_code) -> "y" / "n"   (filled by the web gate)
ANSWERS = {}       # question -> the user's answer              (filled by the web gate)
EVENTS = []        # every tool call, so the web page can show the steps


def set_web_mode(on: bool):
    WEB["on"] = on


def MAXA() -> int:
    return STATE["max"]


def start_run(folder: str, bug_text: str, max_attempts: int = DEFAULT_MAX_ATTEMPTS):
    """Called at the start of every run: reset everything."""
    global PROJECT_DIR
    PROJECT_DIR = Path(folder).resolve()
    BUG_REPORT["text"] = bug_text
    APPROVAL.clear()
    DECISIONS.clear()
    ANSWERS.clear()
    EVENTS.clear()
    STATE["attempts"] = 0
    STATE["max"] = max_attempts
    STATE.update(originals={}, fixes=0, gave_up=False, denied=False)


def _safe_path(rel_path: str) -> Path:
    p = (PROJECT_DIR / rel_path).resolve()
    if PROJECT_DIR not in p.parents and p != PROJECT_DIR:
        raise ValueError("Path is outside the project folder")
    return p


def _code_files():
    for path in sorted(PROJECT_DIR.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file() and path.suffix in CODE_EXT:
            yield path


def _rel(path: Path) -> str:
    return str(path.relative_to(PROJECT_DIR))


# ---------- prints WHICH step / tool is running ----------
STEP_NAMES = {
    "read_bug_report": "STEP 2 - Reading the bug report",
    "search_code": "STEP 3 - Searching the bug keyword",
    "list_bug_files": "STEP 3 - Listing files related to the bug",
    "open_file": "STEP 4 - Opening a file to check the code",
    "ask_permission": "STEP 5 - Asking your permission",
    "apply_fix": "STEP 6 - Fixing the code + explanation",
    "ask_user": "ASK  - Agent has a doubt and asks you",
    "give_up_and_restore": "STEP 7 - Cannot fix -> restoring original files",
}


def logged(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        shown = ", ".join([repr(a)[:50] for a in args] + [f"{k}={repr(v)[:50]}" for k, v in kwargs.items()])
        print(f"\n>>> {STEP_NAMES.get(func.__name__, func.__name__)}")
        print(f"    tool: {func.__name__}({shown})")
        result = func(*args, **kwargs)
        first_line = str(result).strip().splitlines()[0] if str(result).strip() else ""
        print(f"    result: {first_line[:90]}")
        EVENTS.append({"step": STEP_NAMES.get(func.__name__, func.__name__), "tool": func.__name__,
                       "args": shown, "result": first_line[:140]})
        return result
    return wrapper


def _count_attempt() -> str | None:
    """Every search counts as one attempt. After the max attempts we stop."""
    STATE["attempts"] += 1
    if STATE["attempts"] > MAXA():
        return (f"LIMIT REACHED: {MAXA()} attempts are over. Do NOT search again. "
                "Call ask_user to get a hint, or tell the user what you found so far.")
    return None


# ---------- STEP 2 ----------
@tool
@logged
def read_bug_report() -> str:
    """Read the bug report written by the senior developer. Use this FIRST."""
    return BUG_REPORT["text"] or "No bug report found."


# ---------- STEP 3a ----------
@tool
@logged
def search_code(keyword: str) -> str:
    """Search ONE keyword (like 'discount') in every code file.
    Returns file, line number and line. If nothing is found, returns helpful extra information."""
    stop = _count_attempt()
    if stop:
        return stop

    hits, words = [], set()
    for path in _code_files():
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except Exception:
            continue
        for no, line in enumerate(lines, start=1):
            words.update(re.findall(r"[A-Za-z_]{3,}", line.lower()))
            if keyword.lower() in line.lower():
                hits.append(f"{_rel(path)}:{no}: {line.strip()}")

    left = MAXA() - STATE["attempts"]
    if hits:
        return f"(attempt {STATE['attempts']}/{MAXA()})\n" + "\n".join(hits[:40])

    # ---- nothing found: give MORE INFORMATION ----
    files = [_rel(p) for p in _code_files()]
    similar = difflib.get_close_matches(keyword.lower(), words, n=5, cutoff=0.6)
    related = RELATED_WORDS.get(keyword.lower(), [])
    return (
        f"NO MATCH for '{keyword}' (attempt {STATE['attempts']}/{MAXA()}, {left} left).\n"
        f"- Project has {len(files)} code files: {', '.join(files[:15])}\n"
        f"- Similar words that exist in the code: {similar or 'none'}\n"
        f"- Related words you can try: {related or 'think of synonyms of the bug topic'}\n"
        f"- Tip: try list_bug_files with several keywords, or ask_user for a hint."
    )


# ---------- STEP 3b : the "list of files related to the bug" tool ----------
@tool
@logged
def list_bug_files(keywords: str) -> str:
    """Give a ranked LIST OF FILES that may contain the bug.
    keywords = comma separated, e.g. 'discount, offer, percent'.
    Files with more matching lines are shown first."""
    stop = _count_attempt()
    if stop:
        return stop

    keys = [k.strip().lower() for k in keywords.split(",") if k.strip()]
    ranking = []
    for path in _code_files():
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except Exception:
            continue
        line_nos = [n for n, l in enumerate(lines, 1) if any(k in l.lower() for k in keys)]
        name_hit = any(k in path.name.lower() for k in keys)
        if line_nos or name_hit:
            ranking.append((len(line_nos) + (3 if name_hit else 0), _rel(path), line_nos))

    if not ranking:
        return (f"No file matches {keys} (attempt {STATE['attempts']}/{MAXA()}). "
                "Try different or related keywords, or ask_user.")
    ranking.sort(reverse=True)
    out = [f"{i}. {name}  (score {score}, lines {nos[:8]})" for i, (score, name, nos) in enumerate(ranking, 1)]
    return f"Files related to the bug (attempt {STATE['attempts']}/{MAXA()}):\n" + "\n".join(out)


# ---------- STEP 4 ----------
@tool
@logged
def open_file(path: str, start_line: int = 1, end_line: int = 150) -> str:
    """Open a file and show lines with line numbers. path is relative to the project folder.
    For big files use start_line / end_line to read only a part."""
    try:
        lines = _safe_path(path).read_text(encoding="utf-8").splitlines()
    except Exception as e:
        return f"Cannot open file: {e}"
    chunk = lines[start_line - 1 : end_line]
    return "\n".join(f"{start_line + i}: {l}" for i, l in enumerate(chunk))


# ---------- helpers shared by the CLI and the web page ----------
def validate_change(path: str, old_code: str):
    """Is this a change we can even ask about? old_code must appear exactly once in the file."""
    try:
        text = _safe_path(path).read_text(encoding="utf-8")
    except Exception as e:
        return False, f"Cannot open file: {e}"
    n = text.count(old_code)
    if n != 1:
        return False, f"old_code was found {n} times. It must appear exactly once. Use a more exact snippet."
    return True, ""


def diff_text(old_code: str, new_code: str) -> str:
    return "\n".join(difflib.unified_diff(old_code.splitlines(), new_code.splitlines(),
                                          fromfile="before", tofile="after", lineterm=""))


# ---------- ask the human when in doubt ----------
@tool
@logged
def ask_user(question: str) -> str:
    """Ask the human a short question when you are confused or need a hint
    (for example: which value is correct, or which file to look at)."""
    if WEB["on"]:
        return ANSWERS.pop(question, "No answer given.")
    print(f"\n[AGENT QUESTION] {question}")
    return input("Your answer: ").strip() or "No answer given."


# ---------- STEP 5 ----------
@tool
@logged
def ask_permission(path: str, old_code: str, new_code: str, reason: str) -> str:
    """Ask the human for permission BEFORE changing code. Shows old -> new and the reason.
    Must be called before apply_fix."""
    ok, problem = validate_change(path, old_code)
    if not ok:
        return problem

    if WEB["on"]:
        answer = DECISIONS.pop((path, old_code, new_code), "n")     # no decision = NO (the safe default)
    else:
        print("\n" + "=" * 55)
        print("PERMISSION NEEDED")
        print(f"File   : {path}")
        print(f"Reason : {reason}")
        print("Change :")
        print(diff_text(old_code, new_code))
        print("=" * 55)
        answer = input("Apply this fix? (y/n): ").strip().lower()

    if answer == "y":
        APPROVAL[(path, old_code, new_code)] = reason
        return ("Permission GRANTED. Now call apply_fix IMMEDIATELY with exactly the same path, "
                "old_code and new_code, plus an explanation. Do this before any other tool.")
    STATE["denied"] = True
    return "Permission DENIED. Do NOT change anything. Tell the user you left the code as it is."


# ---------- STEP 6 ----------
def _do_fix(path: str, old_code: str, new_code: str, explanation: str) -> str:
    """Really change the file. Only called for changes the user approved."""
    p = _safe_path(path)
    text = p.read_text(encoding="utf-8")
    if path not in STATE["originals"]:                      # first change of this file in this run
        STATE["originals"][path] = text                     # keep the TRUE original in memory
        p.with_suffix(p.suffix + ".bak").write_text(text, encoding="utf-8")
    p.write_text(text.replace(old_code, new_code, 1), encoding="utf-8")
    STATE["fixes"] += 1
    APPROVAL.pop((path, old_code, new_code), None)          # each approval is used only once
    return f"FIXED {path}. Backup saved as {p.name}.bak\nWhy the bug happened: {explanation}"


@tool
@logged
def apply_fix(path: str, old_code: str, new_code: str, explanation: str) -> str:
    """Replace ONLY old_code with new_code (never rewrite the whole file).
    Works only after ask_permission was granted for the same change.
    explanation = why the old code was wrong."""
    if (path, old_code, new_code) not in APPROVAL:
        return "BLOCKED: no permission for this exact change. Call ask_permission first."
    return _do_fix(path, old_code, new_code, explanation)


def apply_pending() -> list:
    """Safety net: apply changes the user APPROVED but the LLM forgot to apply."""
    done = []
    for (path, old_code, new_code), reason in list(APPROVAL.items()):
        if _safe_path(path).read_text(encoding="utf-8").count(old_code) == 1:
            done.append(_do_fix(path, old_code, new_code, f"{reason} (applied at the end because you approved it)"))
    return done


def restore_all() -> list:
    """Put every file changed in this run back to its original text."""
    restored = []
    for path, original in STATE["originals"].items():
        p = _safe_path(path)
        p.write_text(original, encoding="utf-8")
        bak = p.with_suffix(p.suffix + ".bak")
        if bak.exists():
            bak.unlink()                                    # no leftover files
        restored.append(path)
    STATE["originals"] = {}
    STATE["fixes"] = 0
    return restored


def sorry_message(reason: str, restored: list) -> str:
    msg = "\n" + "=" * 55 + "\nSorry, I'm not able to correct this bug.\n"
    if restored:
        msg += f"I restored the original code of: {', '.join(restored)}\n"
    else:
        msg += "I did not change any file.\n"
    msg += f"Reason: {reason}\n"
    msg += "Tip: give me a more exact hint (file name, function name or the exact wrong value) and run me again.\n"
    return msg + "=" * 55


# ---------- STEP 7 ----------
@tool
@logged
def give_up_and_restore(reason: str) -> str:
    """Use this when you CANNOT fix the bug (not found after the attempts, too unsure,
    or a fix you made looks wrong). It restores every changed file to the original
    and shows a sorry message to the user. reason = short explanation why you could not fix it."""
    restored = restore_all()
    STATE["gave_up"] = True
    print(sorry_message(reason, restored))
    return "All files restored to original. Tell the user sorry and explain briefly. Do not call other tools."


ALL_TOOLS = [read_bug_report, search_code, list_bug_files, open_file, ask_user, ask_permission, apply_fix, give_up_and_restore]
