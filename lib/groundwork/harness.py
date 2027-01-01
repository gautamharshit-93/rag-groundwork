"""Runs the user's agent or judge, by command or HTTP, and records what came back."""

import concurrent.futures
import http.client
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import files
from .files import InputError

MAX_REPLY = 20_000_000


class CallError(Exception):
    """One question failed; the run goes on."""


def stop_tree(process):
    """Stop our own child and whatever it started, or a timeout could hang on open pipes."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.kill()


def find_program(name, root):
    """The full path of a program, or None."""
    if Path(name).name != name:  # a path is meant from the project folder
        return shutil.which(str(Path(root) / name))
    # which() finds npx.cmd and the like on Windows; many Linux systems only have python3.
    return shutil.which(name) or (sys.executable if name == "python" else None)


def call_command(command, payload, timeout, root):
    program = find_program(command[0], root)
    try:
        process = subprocess.Popen(
            [program or command[0], *command[1:]], cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env={**os.environ, "PYTHONUTF8": "1"},
            # Ctrl+C is for us: calls that are running, and may be paid, finish within their time limit.
            start_new_session=os.name != "nt", creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    except OSError as error:
        raise InputError(f"cannot start {command[0]!r}: {error}")
    try:
        out, err = process.communicate(json.dumps(payload).encode("utf-8"), timeout=timeout)
    except subprocess.TimeoutExpired:
        stop_tree(process)
        try:
            process.communicate(timeout=3)
        except subprocess.TimeoutExpired:  # something the agent left behind still holds the pipes
            pass
        raise CallError(f"no answer within {timeout:g} seconds")
    if process.returncode:
        tail = err.decode("utf-8", "replace").strip().splitlines()[-1:] or ["no message"]
        raise CallError(f"exit code {process.returncode}: {tail[0][:300]}")
    lines = [line for line in out.decode("utf-8", "replace").split("\n") if line.strip()]
    if not lines:
        raise CallError("printed nothing")
    return lines[-1]  # earlier lines may be logging


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the key in the headers to another address."""

    def redirect_request(self, *args):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


def call_url(url, headers_env, payload, timeout):
    headers = {"Content-Type": "application/json"}
    for header, variable in headers_env.items():
        if variable not in os.environ:
            raise InputError(f"environment variable {variable} (for the {header} header) is not set")
        headers[header] = os.environ[variable]
        if re.search(r"[\r\n]", headers[header]):  # the error that Python raises would show the key
            raise InputError(f"environment variable {variable} holds a line break; remove it")
    request = urllib.request.Request(url, json.dumps(payload).encode("utf-8"), headers, method="POST")
    try:
        with OPENER.open(request, timeout=timeout) as reply:
            return reply.read(MAX_REPLY).decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        moved = ", a redirect; enter the final address in the config" if 300 <= error.code < 400 else ""
        raise CallError(f"HTTP {error.code}{moved}")
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise CallError(f"request failed: {error}")


def call(target, payload, root):
    if target["command"]:
        text = call_command(target["command"], payload, target["timeout_s"], root)
    else:
        text = call_url(target["url"], target["headers_env"], payload, target["timeout_s"])
    try:
        reply = json.loads(text)
    except ValueError:  # also a number with thousands of digits
        raise CallError(f"did not answer with JSON: {text.strip()[:120]!r}")
    if not isinstance(reply, dict):
        raise CallError("answered with JSON that is not an object")
    return reply


def need_target(config, name):
    target = config[name]
    if not target["command"] and not target["url"]:
        raise InputError(f"config: set {name}.command or {name}.url first (see references/formats.md)")
    return target


def in_parallel(items, work, done, parallel):
    """Run work(item) in threads and done(item, result) one at a time. A setup error stops everything."""
    with concurrent.futures.ThreadPoolExecutor(parallel) as pool:
        futures = {pool.submit(work, item): item for item in items}
        try:
            for future in concurrent.futures.as_completed(futures):
                done(futures[future], future.result())
        except BaseException:
            for future in futures:
                future.cancel()
            raise


def git_state(root):
    def git(*args):
        try:
            result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return result.stdout.strip() if result.returncode == 0 else None
    changes = git("status", "--porcelain", "--", ".", ":(exclude).groundwork")
    return {"commit": git("rev-parse", "HEAD"), "uncommitted_changes": bool(changes) if changes is not None else None}


def ask_agent(golden, target, root):
    # The agent sees only what a user would send. Never the answer, sources, tags or split.
    payload = {k: golden[k] for k in ("id", "question", "user", "history") if k in golden}
    started = time.perf_counter()
    try:
        reply = call(target, payload, root)
        problem = files.check_row(reply)
        if problem:
            raise CallError(f"unusable answer: {problem}")
    except CallError as error:
        reply = {"error": str(error)}
    reply.pop("judge", None)  # an agent does not grade itself
    reply.setdefault("latency_ms", round((time.perf_counter() - started) * 1000, 1))
    return {**reply, "id": golden["id"]}


def run_agent(home, config, goldens, name, split, limit, resume, say):
    target = need_target(config, "agent")
    path = home / "runs" / f"{name}.jsonl"
    meta = files.meta_path(path)
    goldens_hash = files.sha256(home / "goldens.jsonl")
    done, started = {}, files.now()
    agent, state = target["command"] or target["url"], git_state(home.parent)
    if path.exists():
        if not resume:
            raise InputError(f"{path} already exists; choose another name, or add --resume to finish it")
        done = files.load_run(path)
        before = files.read_record(meta) if meta.is_file() else {}
        if before and before.get("goldens_sha256") != goldens_hash:
            raise InputError("the golden questions changed since this run started; start a new run")
        if before and (before.get("agent"), before.get("commit")) != (agent, state["commit"]):
            raise InputError("the agent changed since this run started; start a new run, or two versions get mixed")
        started = before.get("started", started)
        state["uncommitted_changes"] = before.get("uncommitted_changes") or state["uncommitted_changes"]
    todo = [g for g in goldens[:limit] if g["id"] not in done]
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"name": name, "split": split, "started": started, "finished": None, "limit": limit,
              "goldens_sha256": goldens_hash, "config_sha256": files.sha256(home / "config.json"),
              "agent": agent, **state}
    files.write_json(meta, record)
    count = [0, 0]

    def save(golden, row):
        files.append_jsonl(path, row)
        count[0] += 1
        count[1] += bool(row.get("error"))
        say(f"{count[0]}/{len(todo)} {golden['id']}" + (f"  ERROR {row['error']}" if row.get("error") else ""))

    in_parallel(todo, lambda g: ask_agent(g, target, home.parent), save, target["parallel"])
    files.write_json(meta, {**record, "finished": files.now()})
    return path, count[0], count[1]


def judge_payload(golden, row, metric):
    """What a judge may see. Not which version answered, and not the other verdict."""
    payload = {"metric": metric, "question": golden["question"], "answer": row.get("answer")}
    if metric == "correct":
        payload["reference"] = golden.get("answer")
    else:
        payload["context"] = [{"id": i, "text": t} for i, t in row.get("context_text", {}).items()]
    return payload


def judgeable(golden, row, metric):
    """None if the judge can decide this one, otherwise the reason it cannot."""
    if metric == "correct" and not golden.get("answer"):
        return "the golden question has no answer to compare with"
    if metric == "faithful" and not row.get("context_text"):
        return "the run has no context_text"
    return None


def run_judge(home, config, goldens, run_path, metric, redo, say):
    from .scoring import unjudged
    target = need_target(config, "judge")
    if not target["name"]:
        raise InputError("config: set judge.name, so verdicts can be tied to the judge that was checked")
    run = files.load_run(run_path)
    others = {r["judge"].get("by") for r in run.values() if r.get("judge")} - {target["name"]}
    if others and not redo:
        raise InputError(f"this run already has verdicts by {sorted(map(str, others))}; add --redo to replace them")
    if redo:
        for row in run.values():
            if row.get("judge", {}).get("by") != target["name"]:
                row.pop("judge", None)
            else:
                row["judge"].pop(metric, None)
    by_id = {g["id"]: g for g in goldens}
    todo, skipped, failed = [], [], []
    for name in unjudged(goldens, run, metric):
        reason = judgeable(by_id[name], run[name], metric)
        if reason:
            skipped.append((name, reason))
        else:
            todo.append(name)

    def work(name):
        try:
            reply = call(target, judge_payload(by_id[name], run[name], metric), home.parent)
            if not isinstance(reply.get("verdict"), bool):
                raise CallError('the judge must answer {"verdict": true or false}')
            return reply
        except CallError as error:
            return {"error": str(error)}

    def save(name, reply):
        if "error" in reply:
            failed.append((name, reply["error"]))
            return
        judge = run[name].setdefault("judge", {})
        judge["by"] = target["name"]
        judge[metric] = reply["verdict"]
        if reply.get("reason"):
            judge[f"{metric}_reason"] = str(reply["reason"])[:1000]
        say(f"{name}: {reply['verdict']}")

    try:
        in_parallel(todo, work, save, target["parallel"])
    finally:
        files.write_jsonl(run_path, run.values())  # keep paid verdicts even if something broke
    return len(todo) - len(failed), skipped, failed
