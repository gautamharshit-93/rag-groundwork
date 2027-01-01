"""The edit guard: a person decides when a file that sets the bar is changed.

Each host sends and expects something different:
- Claude Code: tool_name + tool_input; answers "ask".
- Codex: the same shape, but it ignores "ask" and lets the edit run, so the answer must be "deny".
- Antigravity: toolCall.name + toolCall.args; answers {"decision": "force_ask"}.
"""

import os
import re
from pathlib import Path

from .files import HOME

PROTECTED = ("goldens.jsonl", "config.json", "judge.json", "baseline.jsonl", "history.jsonl")
HELD_OUT = "held_out"
ACTIVE = "active"
NAMES = "|".join(re.escape(n) for n in PROTECTED)

# Shell commands are split into words, not matched as a whole: a slow pattern would run into the hook's
# time limit, and the hosts then let the command through.
WORDS = re.compile(r"""(?:"[^"]*"|'[^']*'|[^\s"'|;&<>()])+|[|;&<>()\n"']""")
FILE = re.compile(rf"(?:^|[/=:]){re.escape(HOME)}/+(?:\./)*({NAMES})$", re.I)
FOLDER = re.compile(rf"(?:^|[/=:]){re.escape(HOME)}/*$", re.I)
MANY = re.compile(rf"(?:^|/){re.escape(HOME)}/+[^/]*[*?][^/]*$", re.I)
IN_CODE = re.compile(rf"{re.escape(HOME)}[/\\]+({NAMES})", re.I)
WRITES = re.compile(r"\bopen\s*\([^)\n]{0,300}[\"'][wax]|write_text|write_bytes|writefile|appendfile|unlink|os\.remove", re.I)
CODE_READS = re.compile(r"\bopen\s*\(|read_text|readfile", re.I)
DEV_ONLY = re.compile(r"(?<![/\w])dev\b")  # picking out the dev rows is fine; /dev/null is something else
WRAPPERS = {"sudo", "env", "time", "xargs", "nohup", "command", "exec", "then", "do", "else", "{", "$", "!"}
SHELLS = {"sh", "bash", "zsh", "dash", "cmd", "powershell", "pwsh", "wsl", "eval", "iex", "invoke-expression"}
ENTER = {"cd", "pushd", "chdir", "sl", "set-location", "push-location"}
REMOVE = {"rm", "rmdir", "rd", "del", "erase", "ri", "remove-item", "shred", "git"}
MOVE = {"mv", "move", "mi", "move-item", "ren", "rni", "rename-item"}
COPY = {"cp", "copy", "cpi", "copy-item", "install", "ln", "rsync"}  # copying a protected file elsewhere is fine
WRITE = {"tee", "tee-object", "truncate", "dd", "sc", "set-content", "ac", "add-content", "clc", "clear-content", "out-file"}
READ = {"cat", "type", "head", "tail", "less", "more", "sed", "awk", "gc", "get-content", "bat", "nl",
        "grep", "rg", "findstr", "sls", "select-string", "jq"}
GIT_CHANGES = {"checkout", "restore", "reset", "clean", "rm", "mv"}
OWN = re.compile(r"\b(?:groundwork(?:\.cmd)?|gw|lib)[\"']?\s+(?:--root\s+(?:\"[^\"]*\"|'[^']*'|\S+)\s+)?"
                 r"(goldens\b[^;|&\n]{0,500}--accept|baseline\s+[^-\s])", re.I)
CHECK = re.compile(r"\bgroundwork(?:\.cmd)?[\"']?\s+guard\s+--check\b", re.I)
READ_TOOLS = ("read", "viewfile", "readfile")
PATCH = re.compile(r"^\*\*\* (?:(?:Add|Update|Delete) File|Move to): (.+)$", re.M)


def protected_path(target, cwd):
    path = Path(str(target))
    if not path.is_absolute():
        path = Path(cwd or ".") / path
    try:
        path = path.resolve()
    except (OSError, ValueError):  # too long, or not a possible path
        path = Path(os.path.normpath(path))
    if path.name.lower() in PROTECTED and path.parent.name.lower() == HOME:
        return path.name
    return None


def own_command(command):
    """groundwork commands that change a protected file by design."""
    match = OWN.search(command)
    return match and ("goldens.jsonl" if match.group(1).lower().startswith("goldens") else "baseline.jsonl")


def simple_commands(command):
    """Yield (words, redirect targets, raw text) for each part between ; | & and line ends."""
    words, targets, start, after = [], [], 0, False
    for match in WORDS.finditer(command):
        word = match.group(0)
        if word in ("|", ";", "&", "\n", "(", ")"):
            if words or targets:
                yield words, targets, command[start:match.start()]
            words, targets, start, after = [], [], match.end(), False
        elif word in "<>":
            after = word == ">"
        else:
            (targets if after else words).append(re.sub(r"[\"']", "", word))
            after = False
    if words or targets:
        yield words, targets, command[start:]


def inspect(command, inside, depth=0):
    """Yield ("change", file) and ("read", file) for the protected files a command touches."""
    for words, targets, raw in simple_commands(command):
        words = [w.replace("\\", "/") for w in words]
        while words and (words[0].lower() in WRAPPERS or re.match(r"\w+=", words[0])):
            words = words[1:]
        verb = re.sub(r"\.exe$", "", words[0].lower().rsplit("/", 1)[-1]) if words else ""
        rest = words[1:]

        def file(word):
            found = FILE.search(word)
            if found:
                return found.group(1)
            bare = word[2:] if word.startswith("./") else word
            return bare if inside and bare.lower() in PROTECTED else None

        def first(items):
            return next(filter(None, map(file, items)), None)

        if verb in SHELLS and depth < 3:  # look into: bash -c "..."
            for word in re.findall(r"\"[^\"]*\"|'[^']*'", raw):
                yield from inspect(word[1:-1], inside, depth + 1)
        if verb in ENTER:
            places = [w for w in rest if not w.startswith("-") and w.lower() != "/d"]
            inside = bool(places and FOLDER.search(places[-1]))
            continue
        hit = first(t.replace("\\", "/") for t in targets)
        if hit:
            yield "change", hit
        options = [w for w in rest if w.startswith("-")]
        plain = [w for w in rest if not w.startswith("-")]
        whole = [w for w in plain if FOLDER.search(w) or MANY.search(w)]
        if verb in ("sed", "perl") and any(re.match(r"-[a-z]*i|--in-place", o) for o in options) or verb in WRITE:
            if first(rest):
                yield "change", first(rest)
        elif verb == "git" and not GIT_CHANGES & set(plain):
            pass
        elif verb in REMOVE and (first(rest) or whole):
            yield "change", first(rest) or HOME
        elif verb in MOVE | COPY and plain:
            lowered = [w.lower() for w in rest]
            goal = rest[lowered.index("-destination") + 1:][:1] if "-destination" in lowered else plain[-1:]
            sources = [w for w in plain if w not in goal]
            into = any(FOLDER.search(g) for g in goal) and any(s.lower().rsplit("/", 1)[-1] in PROTECTED for s in sources)
            taken = verb in MOVE and (first(sources) or any(w in whole for w in sources))
            if first(goal) or into or taken:
                yield "change", first(goal) or first(sources) or HOME
        if verb in READ and first(rest):
            yield "read", next(w for w in rest if file(w))
        code = IN_CODE.search(raw)
        if code and WRITES.search(raw):
            yield "change", code.group(1)
        elif code and CODE_READS.search(raw):
            yield "read", code.group(0)


def shows_held_out(target, cwd):
    """True if this is a golden file with held-out questions in it."""
    path = Path(target.strip("\"'"))
    if not path.is_absolute():
        path = Path(cwd) / path
    if not path.is_file():  # the shell may be in another folder, or already in this one
        home = Path(cwd) if Path(cwd).name.lower() == HOME else Path(cwd) / HOME
        path = home / path.name
    try:
        return path.name.lower() == "goldens.jsonl" and '"held_out"' in path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return False


def find_protected(payload):
    """Return (host, protected file, HELD_OUT, or None)."""
    if "toolCall" in payload:
        host, args = "antigravity", payload["toolCall"].get("args") or {}
    else:
        host = "codex" if payload.get("tool_name") == "apply_patch" or "turn_id" in payload else "claude"
        args = payload.get("tool_input") or {}
        if isinstance(args, str):
            args = {"command": args}
    cwd = payload.get("cwd") or (payload.get("workspacePaths") or ["."])[0]
    tool = payload["toolCall"].get("name") if "toolCall" in payload else payload.get("tool_name")
    reading = str(tool or "").lower().replace("_", "") in READ_TOOLS
    for key, value in args.items():
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            value = " ".join(value)
        if not isinstance(value, str):
            continue
        name = key.lower().replace("_", "")
        if name in ("command", "commandline", "cmd", "input", "patch"):
            if CHECK.search(value):
                return host, ACTIVE
            if "*** Begin Patch" in value:
                hits = [protected_path(p.strip(), cwd) for p in PATCH.findall(value)]
                if any(hits):
                    return host, next(filter(None, hits))
                continue
            touched = list(inspect(value, Path(cwd).name.lower() == HOME))
            for what, file in touched:
                if what == "change":
                    return host, file
            # Codex cannot ask, and this is its only way to add what the person agreed to.
            if host != "codex" and own_command(value):
                return host, own_command(value)
            if not DEV_ONLY.search(value) and any(shows_held_out(f, cwd) for what, f in touched if what == "read"):
                return host, HELD_OUT
        elif name.endswith(("path", "file", "uri")):
            value = re.sub(r"^file://(?:/(?=[A-Za-z]:))?", "", value)
            if reading:
                if shows_held_out(value, cwd):
                    return host, HELD_OUT
                continue
            hit = protected_path(value, cwd)
            if hit:
                return host, hit
    return host, None


def answer(host, reason, ask="", stopped=""):
    """ask is for a person who can approve, stopped tells Codex what to do instead."""
    if host == "antigravity":
        return {"decision": "force_ask", "reason": f"{reason} {ask}".strip()}
    decision, extra = ("deny", stopped) if host == "codex" else ("ask", ask)
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                   "permissionDecisionReason": f"{reason} {extra}".strip()}}


def decide(payload):
    host, name = find_protected(payload)
    if not name:
        return None
    if name == ACTIVE:  # stopping the check is the proof that the guard sees commands
        reason = "[groundwork] GUARD: on. This check is stopped on purpose; carry on."
        if host == "antigravity":
            return {"decision": "deny", "reason": reason}
        return answer("codex", reason)
    if name == HELD_OUT:
        return answer(host, "[groundwork] This would show the held-out questions, and they only work while nobody "
                            "tunes on them. Use `gw goldens --show` to see the dev questions.")
    return answer(host, f"[groundwork] {name} decides whether the RAG agent passes its checks.",
                  "Approve only if you want the check itself to change.",
                  "The change was stopped. Show the person what you wanted to change, so that they can do it. "
                  "New questions they agreed to go through `gw goldens --accept <draft>`.")
