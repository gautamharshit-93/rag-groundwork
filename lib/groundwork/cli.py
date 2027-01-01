"""The gw command. Exit codes: 0 ok, 1 a check failed, 2 the input or setup is unusable."""

import argparse
import json
import math
import random
import re
import shutil
import sys
from pathlib import Path

from . import __version__, corpus, files, guard, harness, hunt, report, scoring
from .files import DEFAULT_CONFIG, HOME, InputError, JUDGED, METRICS
from .scoring import LOWER_IS_BETTER, RELATIVE, mean


def show(value, name=""):
    if value is None:
        return "-"
    if name == "latency_ms":
        return f"{value:.0f}"
    return f"{value:.4f}" if name == "cost_usd" else f"{value:.3f}"


def as_json(value):
    print(json.dumps(value, indent=2, ensure_ascii=False))
    return 0


# ---------- setup and golden questions ----------

def cmd_init(args, home):
    home.mkdir(parents=True, exist_ok=True)
    path = home / "config.json"
    if path.exists():
        print(f"{path} already exists; left unchanged")
        return 0
    files.write_json(path, DEFAULT_CONFIG)
    print(f"created {path}. The gate limits are starting points; agree your own.")
    return 0


def cmd_goldens(args, home):
    path = home / "goldens.jsonl"
    if args.show:
        rows = [r for r in files.read_jsonl(path) if r.get("split", "dev") == "dev"]
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))
        return 0
    if args.accept:
        old = files.read_jsonl(path) if path.is_file() else []
        new = files.read_jsonl(args.accept)
        rows = old + new
    else:
        rows, new = files.read_jsonl(args.file or path), None
    errors, warnings = files.check_goldens(rows)
    for text in errors:
        print(f"ERROR {text}")
    for text in warnings:
        print(f"WARN  {text}")
    if new is not None and errors:
        print("nothing was added")
        return 1
    if new is not None:
        files.load_config(home)  # refuse to add to a project that is not set up
        files.write_jsonl(path, rows)
        print(f"added {len(new)} questions")
    held = sum(r.get("split") == "held_out" for r in rows)
    print(f"{len(rows)} questions: {len(rows) - held} dev, {held} held_out, "
          f"{sum(not r.get('answerable', True) for r in rows)} unanswerable")
    return 1 if errors else 0


# ---------- running ----------

def cmd_run(args, home):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", args.name):
        raise InputError("the run name may hold letters, digits, dots, hyphens and underscores")
    config, goldens = files.load_config(home), files.load_goldens(home, args.split)
    path, ran, errors = harness.run_agent(home, config, goldens, args.name, args.split, args.limit,
                                          args.resume, lambda text: print(text, file=sys.stderr))
    print(f"{path}: asked {ran} questions, {errors} failed")
    if args.limit and args.limit < len(goldens):
        print(f"a trial of {args.limit} of {len(goldens)} questions; add --resume without --limit to finish it")
    return 1 if errors else 0


def cmd_judge(args, home):
    config, goldens = files.load_config(home), files.load_goldens(home, args.split)
    count, skipped, failed = harness.run_judge(home, config, goldens, args.run, args.metric, args.redo,
                                               lambda text: print(text, file=sys.stderr))
    for name, reason in skipped:
        print(f"SKIP  {name}: {reason}")
    for name, reason in failed:
        print(f"FAIL  {name}: {reason}")
    print(f"{count} verdicts added, {len(skipped)} skipped, {len(failed)} failed")
    return 1 if skipped or failed else 0


# ---------- looking for one mistake, before there are golden questions ----------

def cmd_hunt(args, home):
    drafts, library = hunt.read_drafts(args.drafts), hunt.Library(args.docs)
    target = hunt.connection(args.agent, lambda: files.load_config(home), home.parent)
    ready = []
    for draft in drafts:
        problem = hunt.draft_problem(draft, library)
        if problem:
            print(f"SKIP  {draft['id']}: {problem}")
        else:
            ready.append(draft)
    print(f"{len(library.documents)} documents read, {len(library.unreadable)} not readable as text")
    if not ready:
        raise InputError("no usable draft, so nothing was asked")
    first, repeats = len(ready) * len(hunt.WORDINGS), 2 * min(len(ready), hunt.MAX_REPEATED)
    if args.check:
        print(f"{len(ready)} drafts ready, {len(drafts) - len(ready)} skipped. A hunt would make {first} calls, "
              f"and at most {first + repeats} with repeats. Nothing was asked.")
        return 0
    path, cards_path = hunt.new_files(home / "hunts")
    sys.stdout.flush()  # captured output should keep its order
    job = hunt.Hunt(ready, library, target, home.parent, lambda row: files.append_jsonl(path, row),
                    lambda text: print(text, file=sys.stderr))
    missing = job.run()
    cards, counts, conflicts = hunt.results(job)
    answered = counts[hunt.RIGHT] + counts[hunt.UNCLEAR] + counts[hunt.SUSPECT]
    if missing or job.late:
        why = f"after {job.seconds:g} seconds" if job.late else f"because the first {hunt.GIVE_UP} calls failed"
        print(f"Stopped {why}; {missing} questions not answered")
    if not answered:
        errors = [row["error"] for row in job.rows if row.get("error")]
        raise InputError(f"the agent gave no usable reply, so the hunt stopped: {errors[0] if errors else 'no answer in time'}. "
                         f"Commands run in {home.parent}")
    if cards:
        files.write_jsonl(cards_path, cards)
        print(f"\n{cards[0]['card']}\n  Is this a mistake?\n")
        if len(cards) > 1:
            print(f"{len(cards) - 1} more in the cards file")
    print(f"{answered} questions answered, {counts[hunt.FAILED]} failed: {counts[hunt.RIGHT]} as in the document, "
          f"{counts[hunt.UNCLEAR]} unclear, {counts[hunt.SUSPECT]} different. {counts['repeats']} repeats.")
    for name, text in (("unstable", "different, but not every time"), ("not fully repeated", "different, but not fully repeated"),
                       ("not repeated", "different, but not repeated")):
        if counts[name]:
            print(f"{counts[name]} {text}")
    shown = set()
    for draft, row in conflicts:
        if draft["id"] in shown:
            continue
        shown.add(draft["id"])
        other = row["conflict"]
        print(f"\nPossible conflict, please check. Either the documents disagree, or the agent used the wrong passage:\n"
              f"  Asked     {hunt.shorten(row['question'])}\n  Answered  {hunt.shorten(row['answer'])}\n"
              f"  {draft['document']}, line {draft['line']}: {hunt.shorten(draft['quote'])}\n"
              f"  {other['source']}, line {other['line']}: {other['text']}")
    if not cards:
        rows = hunt.worth_a_look(job)
        if rows:
            print("\nNot confirmed, but worth a look:")
        for row in rows:
            what = "different" if row["verdict"] == hunt.SUSPECT else "unclear"
            print(f"  Asked     {hunt.shorten(row['question'])}\n  Answered  {hunt.shorten(row['answer'])}  ({what})")
        if counts[hunt.SUSPECT]:
            print(f"\nNo confirmed mismatch, but {counts[hunt.SUSPECT]} answers differ from the document. Please read them.")
        else:
            print("\nNo mismatch found. This does not show that the agent is right.")
    print(f"answers: {path}" + (f"\ncards: {cards_path}" if cards else ""))
    return 1 if cards else 0


# ---------- checking the judge ----------

def cmd_labels(args, home):
    goldens = {g["id"]: g for g in files.load_goldens(home, args.split)}
    run = files.load_run(args.run)
    if Path(args.out).exists():
        raise InputError(f"{args.out} already exists; labels are work, so it is not replaced")
    judged = [i for i, r in run.items() if i in goldens and r.get("judge", {}).get(args.metric) is not None]
    if not judged:
        raise InputError(f"no {args.metric} verdicts in this run")
    # Half of each verdict where possible: a sample of only good answers cannot test a judge.
    rng = random.Random(7)
    groups = [[i for i in judged if run[i]["judge"][args.metric] is v] for v in (False, True)]
    for group in groups:
        rng.shuffle(group)
    few, many = sorted(groups, key=len)
    chosen = few[: args.count // 2]
    chosen += many[: args.count - len(chosen)]
    rng.shuffle(chosen)
    files.write_jsonl(args.out, [
        {"id": i, "human": None, **{k: v for k, v in harness.judge_payload(goldens[i], run[i], args.metric).items()}}
        for i in chosen])
    print(f"wrote {len(chosen)} answers to {args.out}. A person sets human to true or false in each line.")
    return 0


def cmd_judge_check(args, home):
    limits = files.load_config(home)["judge"]
    rows, name = files.read_jsonl(args.labels), args.judge
    if args.run:
        run = files.load_run(args.run)
        for row in rows:
            judge = run.get(str(row.get("id")), {}).get("judge", {})
            row["judge"] = judge.get(args.metric)
            if name and judge.get("by") != name:
                raise InputError(f"{row.get('id')}: judged by {judge.get('by')!r}, not {name!r}")
            name = judge.get("by")
    if not name:
        raise InputError("name the judge with --judge")
    result = scoring.agreement(rows)
    problems = []
    if result["n"] < limits["min_labels"]:
        problems.append(f"only {result['n']} labels, {limits['min_labels']} needed")
    if result["kappa"] is None:
        problems.append("all labels are the same, so agreement cannot be measured; add good and bad answers")
    elif result["kappa"] < limits["min_kappa"]:
        problems.append(f"kappa {result['kappa']:.2f} is below {limits['min_kappa']}")
    print(f"labels {result['n']}, agreement {result['agreement']:.2f}, kappa {show(result['kappa'])}, "
          f"bad answers the judge let through {show(result['missed_bad_answers'])}")
    for text in problems:
        print(f"FAIL  {text}")
    if args.save:
        path = home / "judge.json"
        records = files.read_record(path) if path.is_file() else {}
        records[args.metric] = {**result, "judge": name, "ok": not problems, "checked": files.now()}
        files.write_json(path, records)
    print("JUDGE: ok" if not problems else "JUDGE: not usable")
    return 1 if problems else 0


def judge_problem(home, metric, run):
    """Why a judged metric cannot be trusted yet, or None."""
    path = home / "judge.json"
    record = files.read_record(path).get(metric) if path.is_file() else None
    if not isinstance(record, dict) or not isinstance(record.get("judge"), str):
        return "the judge was never checked against human labels (gw judge-check --save)"
    if record.get("ok") is not True:
        return "the judge failed its check against human labels"
    names = {r["judge"].get("by") for r in run.values() if r.get("judge", {}).get(metric) is not None}
    if names - {record["judge"]}:
        return f"verdicts come from {sorted(map(str, names))}, but {record['judge']!r} was checked"
    return None


# ---------- reading results ----------

def print_summary(summary):
    print(f"{'metric':<16}{'value':>10}{'n':>6}")
    for name in METRICS:
        item = summary[name]
        extra = f"   p95 {item['p95']:.0f}" if "p95" in item else ""
        print(f"{name:<16}{show(item['mean'], name):>10}{item['n']:>6}{extra}")


def by_tag(goldens, cases):
    slices = {}
    for golden in goldens:
        for tag in golden.get("tags", []):
            slices.setdefault(str(tag), []).append(cases[golden["id"]])
    return {tag: scoring.summarise(rows) for tag, rows in sorted(slices.items())}


def cmd_score(args, home):
    config, goldens = files.load_config(home), files.load_goldens(home, args.split)
    cases, unknown = scoring.score_run(goldens, files.load_run(args.run), config)
    summary, slices = scoring.summarise(list(cases.values())), by_tag(goldens, cases)
    if args.json:
        return as_json({"split": args.split, "k": config["k"], "summary": summary,
                        "slices": slices, "cases": cases, "ignored_ids": unknown})
    print(f"split {args.split}, k={config['k']}, {len(goldens)} questions\n")
    print_summary(summary)
    if slices:
        names = ["recall@k", "context_recall", "correct", "abstain_ok"]
        print("\n" + f"{'tag':<20}{'questions':>10}" + "".join(f"{n:>16}" for n in names))
        for tag, item in slices.items():
            print(f"{tag:<20}{item['complete']['n']:>10}"
                  + "".join(f"{show(item[n]['mean']):>16}" for n in names))
    if unknown:
        print(f"\nignored {len(unknown)} run rows that are not in this split")
    return 0


def compare_runs(goldens, base, cand, config):
    """Return (comparison, metrics left out because different judges decided them)."""
    result = scoring.compare(scoring.score_run(goldens, base, config)[0], scoring.score_run(goldens, cand, config)[0])
    left_out = [m for m in JUDGED if scoring.judges_differ(base, cand, m)]
    return {name: item for name, item in result.items() if name not in left_out}, left_out


def cmd_compare(args, home):
    config, goldens = files.load_config(home), files.load_goldens(home, args.split)
    base, cand = files.load_run(args.base), files.load_run(args.candidate)
    result, left_out = compare_runs(goldens, base, cand, config)
    if args.json:
        return as_json(result)
    for label, run in ((args.base, base), (args.candidate, cand)):
        missing = sum(g["id"] not in run for g in goldens)
        if missing:
            print(f"WARN  {label}: {missing} of {len(goldens)} questions are missing and count as failures")
    for name in left_out:
        print(f"WARN  {name} is left out: different judges decided it in the two runs")
    print(f"{'metric':<16}{'change':>10}{'95% interval':>24}{'n':>6}  verdict")
    for name, item in result.items():
        interval = f"[{show(item['low'], name)}, {show(item['high'], name)}]"
        print(f"{name:<16}{show(item['delta'], name):>10}{interval:>24}{item['n']:>6}  {item['verdict']}")
    for name in ("recall@k", "correct", "abstain_ok", "access_ok", "no_leak"):
        if result.get(name, {}).get("worse_cases"):
            print(f"\n{name} got worse on: {', '.join(result[name]['worse_cases'])}")
    print('\n"unclear" means this set cannot tell the two apart. It does not mean they are equal.')
    return 0


def diagnose(goldens, run, config):
    groups = {}
    for golden in goldens:
        stage = scoring.diagnose_case(golden, run.get(golden["id"]), config)
        groups.setdefault(stage, []).append(golden["id"])
    order = list(scoring.STAGES)
    return dict(sorted(groups.items(), key=lambda g: (g[0] == "ok", g[0] != "leaked", -len(g[1]), order.index(g[0]))))


def cmd_diagnose(args, home):
    config, goldens = files.load_config(home), files.load_goldens(home, args.split)
    groups = diagnose(goldens, files.load_run(args.run), config)
    if args.json:
        return as_json(groups)
    print(f"{len(groups.get('ok', []))} of {len(goldens)} questions are ok\n")
    for stage, ids in groups.items():
        if stage != "ok":
            print(f"{stage}: {len(ids)}\n  {scoring.STAGES[stage]}\n  {', '.join(ids)}\n")
    return 0


def cmd_report(args, home):
    config, goldens = files.load_config(home), files.load_goldens(home, args.split)
    run = files.load_run(args.run)
    cases, _ = scoring.score_run(goldens, run, config)
    compared = None
    if args.base:
        compared, _ = compare_runs(goldens, files.load_run(args.base), run, config)
    meta = files.meta_path(args.run)
    out = Path(args.out) if args.out else home / "reports" / f"{Path(args.run).stem}.html"
    files.write_text(out, report.render(
        Path(args.run).stem, args.split, goldens, run, cases, scoring.summarise(list(cases.values())),
        by_tag(goldens, cases), diagnose(goldens, run, config), compared,
        files.read_record(meta) if meta.is_file() else {}, config, show))
    print(f"wrote {out}. It holds questions and answers, so share it with the same care.")
    return 0


# ---------- deciding ----------

def gate(home, config, goldens, run_path, split):
    """Return (failures, notes, summary)."""
    run = files.load_run(run_path)
    cases, _ = scoring.score_run(goldens, run, config)
    summary = scoring.summarise(list(cases.values()))
    failures, notes = [], []
    if not config["gates"]:
        raise InputError("config: no gates are set, so there is nothing to pass")
    for name, limit in config["gates"].items():
        value, n = summary[name]["mean"], summary[name]["n"]
        if value is None:
            failures.append(f"{name}: not measured")
            continue
        if name in JUDGED:
            missing = scoring.unjudged(goldens, run, name)
            if missing:
                failures.append(f"{name}: {len(missing)} answers have no verdict")
            problem = judge_problem(home, name, run)
            if problem:
                failures.append(f"{name}: {problem}")
        ok = limit.get("min", -math.inf) <= value <= limit.get("max", math.inf)
        text = f"{name}: {show(value, name)} (n={n}), limit {json.dumps(limit)}"
        (notes if ok else failures).append(text)

    meta = files.meta_path(run_path)
    if meta.is_file():
        record = files.read_record(meta)
        if record.get("goldens_sha256") != files.sha256(home / "goldens.jsonl"):
            failures.append("the golden questions changed after this run; run the agent again")
        if not record.get("finished"):
            failures.append("this run did not finish")
        if record.get("uncommitted_changes"):
            notes.append("the run was made with uncommitted changes, so it matches no commit")
    else:
        notes.append("this run was not made by `gw run`, so its version is not recorded")
    for name in ("access_ok", "no_leak"):
        if name not in config["gates"]:
            notes.append(f"{name} is not a gate" + ("" if summary[name]["n"] else ", and no question tests it"))

    baseline = home / "baseline.jsonl"
    if baseline.is_file():
        base = files.load_run(baseline)
        # Only questions the baseline knows: counting its gaps as failures would hide a regression.
        known = [g for g in goldens if g["id"] in base]
        if not known:
            failures.append(f"the baseline has no answers for the {split} questions; save a run made with --split all")
        else:
            if len(known) < len(goldens):
                notes.append(f"the baseline lacks {len(goldens) - len(known)} of {len(goldens)} questions; "
                             "regressions were checked on the rest")
            compared, left_out = compare_runs(known, base, run, config)
            failures += [f"{m}: another judge decided the baseline; judge it again with --redo and save it"
                         for m in left_out if m in config["gates"]]
            for name in config["gates"]:
                item = compared.get(name)
                if not item:
                    continue
                drop = item["delta"] if name in LOWER_IS_BETTER else -item["delta"]
                if item["verdict"] == "worse" or (name not in RELATIVE and drop > config["max_drop"] + 1e-9):
                    failures.append(f"{name}: worse than the baseline by {show(drop, name)} ({item['verdict']})")
    else:
        notes.append("no baseline saved, so regressions were not checked")
    return failures, notes, summary


def cmd_gate(args, home):
    config, goldens = files.load_config(home), files.load_goldens(home, args.split)
    failures, notes, summary = gate(home, config, goldens, args.run, args.split)
    history = home / "history.jsonl"
    if args.split != "dev":
        rows = files.read_jsonl(history) if history.is_file() else []
        looks = len({str(r.get("run_sha256")) for r in rows if r.get("split") in ("held_out", "all")})
        notes.append(f"held_out was used for {looks} earlier runs; the more often, the less it proves")
    files.append_jsonl(history, {
        "at": files.now(), "split": args.split, "passed": not failures, "failures": failures,
        "run": Path(args.run).name, "run_sha256": files.sha256(args.run),
        "goldens_sha256": files.sha256(home / "goldens.jsonl"),
        "config_sha256": files.sha256(home / "config.json"),
        "metrics": {n: summary[n]["mean"] for n in METRICS},
    })
    if args.json:
        as_json({"passed": not failures, "failures": failures, "notes": notes, "summary": summary})
        return 1 if failures else 0
    for text in failures:
        print(f"FAIL  {text}")
    for text in notes:
        print(f"      {text}")
    print("GATE: pass" if not failures else "GATE: fail")
    return 1 if failures else 0


def cmd_baseline(args, home):
    files.load_config(home)
    run = files.load_run(args.run)
    missing = sum(g["id"] not in run for g in files.load_goldens(home, "all"))
    shutil.copyfile(args.run, home / "baseline.jsonl")
    print(f"baseline is now {args.run}")
    if missing:
        print(f"WARN  it lacks {missing} questions, so changes there go unnoticed; use a run made with --split all")
    return 0


# ---------- production ----------

def cmd_monitor(args, home):
    config = files.load_config(home)
    before, after = (scoring.live_metrics(files.load_run(p).values(), config) for p in (args.before, args.after))
    out, bad = {}, False
    for name, better in scoring.LIVE.items():
        verdict = "not logged"
        if before[name] and after[name]:
            verdict = scoring.shift(before[name], after[name], better, name in RELATIVE)
        out[name] = {"before": mean(before[name]), "after": mean(after[name]),
                     "n": [len(before[name]), len(after[name])], "verdict": verdict}
        bad = bad or verdict in ("worse", "shifted")
    if args.json:
        as_json(out)
        return 1 if bad else 0
    print(f"{'signal':<18}{'before':>10}{'after':>10}{'n':>14}  verdict")
    for name, item in out.items():
        n = "/".join(map(str, item["n"]))
        print(f"{name:<18}{show(item['before'], name):>10}{show(item['after'], name):>10}{n:>14}  {item['verdict']}")
    print("MONITOR: look into the lines above" if bad else "MONITOR: nothing clearly changed for the worse")
    return 1 if bad else 0


# ---------- corpus ----------

def cmd_corpus(args, home):
    path = home / "corpus.json"
    if args.action in ("snapshot", "lint") and not args.folder:
        raise InputError(f"{args.action} needs the corpus folder")
    if args.action == "lint":
        problems, notes, count = corpus.lint(args.folder)
        for name, line, what in problems:
            print(f"{name}{f':{line}' if line else ''}: {what}")
        for text in notes:
            print(f"note  {text}")
        print(f"CORPUS: {count} files, {len(problems)} problems, {len(notes)} not checked")
        return 1 if problems else 0
    if args.action == "snapshot":
        files.load_config(home)
        found = corpus.snapshot(args.folder)
        folder = Path(args.folder).resolve()
        try:  # so that a colleague can check it in their own copy
            folder = folder.relative_to(home.parent)
        except ValueError:
            pass
        folder = folder.as_posix()
        files.write_json(path, {"folder": folder, "taken": files.now(), "files": found})
        print(f"recorded {len(found)} files")
        return 0
    if not path.is_file():
        raise InputError("no snapshot; run `gw corpus snapshot <folder>` right after indexing")
    record = files.read_record(path, folder=str, taken=str, files=dict)
    folder = args.folder or home.parent / record["folder"]
    old, new = record["files"], corpus.snapshot(folder)
    groups = {
        "added": sorted(set(new) - set(old)),
        "changed": sorted(f for f in old if f in new and old[f] != new[f]),
        "removed": sorted(set(old) - set(new)),
    }
    for label, names in groups.items():
        for name in names:
            print(f"{label:<8}{name}")
    if any(groups.values()):
        print(f"CORPUS: index is out of date (snapshot from {record['taken']})")
        return 1
    print(f"CORPUS: unchanged since {record['taken']}")
    return 0


def cmd_chunks(args, home):
    config = files.load_config(home)
    goldens = files.load_goldens(home, "all") if (home / "goldens.jsonl").is_file() else []
    if any(g.get("split") == "held_out" for g in goldens):
        hidden = [g for g in goldens if g.get("split") == "held_out"]
        goldens = [g for g in goldens if g.get("split") != "held_out"]
    else:
        hidden = []
    rows = files.read_jsonl(args.file)
    problems, facts = corpus.check_chunks(rows, goldens, config, args.max_chars)
    known = set(scoring.normalise([r["id"] for r in rows], config["match"]))
    missing = {s for g in hidden for s in scoring.normalise(g.get("relevant", []), config["match"])} - known
    if missing:
        problems.append(f"{len(missing)} sources of held_out questions are not in the index")
    for text in problems[:50]:
        print(text)
    if len(problems) > 50:
        print(f"and {len(problems) - 50} more")
    print(", ".join(f"{k.replace('_', ' ')} {v}" for k, v in facts.items()))
    print(f"CHUNKS: {len(problems)} problems")
    return 1 if problems else 0


# ---------- memory and overview ----------

def cmd_learn(args, home):
    path = home / "learnings.jsonl"
    if args.action == "add":
        files.load_config(home)
        if not args.key or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", args.key):
            raise InputError("--key must be lower-case words joined by hyphens")
        if not args.text or not args.evidence:
            raise InputError("--text and --evidence are both needed")
        files.append_jsonl(path, {"at": files.now(), "key": args.key, "text": args.text, "evidence": args.evidence})
        print(f"saved {args.key}")
        return 0
    latest = {str(r.get("key")): r for r in files.read_jsonl(path)} if path.is_file() else {}
    for key, row in latest.items():
        print(f"{key}: {row.get('text')} (evidence: {row.get('evidence')})")
    if not latest:
        print("no learnings yet")
    return 0


def cmd_status(args, home):
    """Where the project stands, and the first thing that is missing."""
    root, facts, following = home.parent, [], []

    def fact(label, ok, detail, step):
        facts.append({"item": label, "ok": bool(ok), "detail": detail})
        if not ok:
            following.append(step)

    design = root / "docs/rag/design.md"
    fact("design", design.is_file(), str(design.relative_to(root)) if design.is_file() else "none", "rag-design")
    review = root / "docs/rag/review.md"
    fact("review", review.is_file(), "written" if review.is_file() else "none", "rag-review")
    try:
        config = files.load_config(home)
        fact("config", True, "gate limits are still the defaults" if config["gates"] == DEFAULT_CONFIG["gates"] else "ok", "")
    except InputError as error:
        config = None
        fact("config", False, str(error).splitlines()[0], "gw init")
    goldens_file = home / "goldens.jsonl"
    if goldens_file.is_file():
        try:
            rows = files.read_jsonl(goldens_file)
            errors, warnings = files.check_goldens(rows)
        except (InputError, UnicodeDecodeError) as error:
            rows, errors, warnings = [], [error], []
        fact("goldens", not errors, f"{len(rows)} questions, {len(errors)} errors, {len(warnings)} warnings", "rag-goldens")
    else:
        fact("goldens", False, "none", "rag-goldens")
    target = config and (config["agent"]["command"] or config["agent"]["url"])
    fact("agent", target, "connected" if target else "not connected", "rag-build")
    runs = sorted((home / "runs").glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
    fact("runs", runs, f"{len(runs)}, latest {runs[-1].name}" if runs else "none", "rag-eval")
    judge = home / "judge.json"
    records = files.read_json(judge) if judge.is_file() else {}
    if not isinstance(records, dict) or not all(isinstance(r, dict) and "ok" in r for r in records.values()):
        records = {}
    facts.append({"item": "judge", "ok": all(r["ok"] for r in records.values()) if records else None,
                  "detail": ", ".join(f"{m} {'ok' if r['ok'] else 'failed'}" for m, r in records.items()) or "not checked against people"})
    baseline = (home / "baseline.jsonl").is_file()
    history = files.read_jsonl(home / "history.jsonl") if (home / "history.jsonl").is_file() else []
    last = [r for r in history if r.get("split") != "dev" and "passed" in r and "at" in r][-1:]
    fact("ship gate", last and last[0]["passed"],
         f"{'passed' if last[0]['passed'] else 'failed'} {last[0]['at']}" if last else "never run on held_out", "rag-ship")
    fact("baseline", baseline, "saved" if baseline else "none", "gw baseline <run>")
    if last and not last[0]["passed"]:
        following.insert(0, "rag-diagnose")
    elif target:  # with a running agent, measuring comes before paperwork
        following.sort(key=lambda step: step in ("rag-design", "rag-review"))
    result = {"version": __version__, "facts": facts, "next": following[0] if following else None}
    if args.json:
        return as_json(result)
    for item in facts:
        mark = {True: "ok", False: "--", None: "  "}[item["ok"]]
        print(f"{mark}  {item['item']:<10}{item['detail']}")
    print(f"next: {result['next'] or 'nothing is missing'}")
    return 0


def cmd_guard(args, home):
    if args.check:  # an active guard stops this command before it starts
        print("GUARD: off. Nothing protects the test questions and limits in this session.\n"
              "Codex: open /hooks, trust the groundwork hook, and start a new session.\n"
              "Other hosts: see docs/install.md. If you typed this in your own terminal, this result means nothing.")
        return 1
    try:
        raw = sys.stdin.buffer.read()
        decision = guard.decide(json.loads(raw.decode("utf-8-sig")))
    except Exception:  # an unreadable request must reach a person, not slip through
        host = "antigravity" if b'"toolCall"' in raw else "codex" if b'"turn_id"' in raw else "claude"
        decision = guard.answer(host, "[groundwork] Could not read this edit request, so please check it yourself.")
    if decision:
        print(json.dumps(decision))
    return 0


# ---------- arguments ----------

def build_parser():
    parser = argparse.ArgumentParser(prog="gw", description="Deterministic checks for RAG agents.")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--root", default=".", help="project folder that holds .groundwork (default: here)")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    def add(name, function, text, split=None, json_output=False):
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(function=function)
        if split:
            sub.add_argument("--split", choices=["dev", "held_out", "all"], default=split)
        if json_output:
            sub.add_argument("--json", action="store_true")
        return sub

    def count(text):
        if not text.isdigit() or int(text) < 1:
            raise argparse.ArgumentTypeError("must be a whole number of at least 1")
        return int(text)

    add("status", cmd_status, "show where the project stands and what comes next", json_output=True)
    add("init", cmd_init, "create .groundwork/config.json")
    sub = add("goldens", cmd_goldens, "check the golden questions, show the dev ones, or add approved ones")
    only = sub.add_mutually_exclusive_group()
    only.add_argument("file", nargs="?")
    only.add_argument("--show", action="store_true", help="print the dev questions only")
    only.add_argument("--accept", metavar="DRAFT", help="add the questions in this file, once a person agreed")
    sub = add("run", cmd_run, "ask your agent every question and record the answers", "dev")
    sub.add_argument("name")
    sub.add_argument("--limit", type=count, help="only the first N questions, as a trial")
    sub.add_argument("--resume", action="store_true", help="finish an interrupted run or a trial")
    sub = add("hunt", cmd_hunt, "ask about facts in the documents, and show one answer that does not match")
    sub.add_argument("drafts", help="up to 8 facts, one JSON object per line")
    sub.add_argument("--docs", required=True, help="folder with the documents")
    sub.add_argument("--agent", help="JSON file that says how to reach the agent (default: agent in the config)")
    sub.add_argument("--check", action="store_true", help="only check the input and count the calls")
    sub = add("judge", cmd_judge, "have your judge decide on the answers of a run", "dev")
    sub.add_argument("run")
    sub.add_argument("--metric", choices=JUDGED, required=True)
    sub.add_argument("--redo", action="store_true", help="replace existing verdicts")
    sub = add("labels", cmd_labels, "write a sheet for a person to label, without the judge's verdicts", "dev")
    sub.add_argument("run")
    sub.add_argument("--metric", choices=JUDGED, required=True)
    sub.add_argument("--out", required=True)
    sub.add_argument("--count", type=count, default=60)
    sub = add("judge-check", cmd_judge_check, "compare a judge with human labels")
    sub.add_argument("labels")
    sub.add_argument("--run", help="the judged run that the label sheet came from")
    sub.add_argument("--metric", choices=JUDGED, required=True)
    sub.add_argument("--judge", help="judge name, as written in judge.by")
    sub.add_argument("--save", action="store_true")
    add("score", cmd_score, "score one run", "dev", True).add_argument("run")
    add("diagnose", cmd_diagnose, "group failures by the first stage that broke", "dev", True).add_argument("run")
    sub = add("compare", cmd_compare, "compare two runs question by question", "dev", True)
    sub.add_argument("base")
    sub.add_argument("candidate")
    sub = add("report", cmd_report, "write a run as one HTML page", "dev")
    sub.add_argument("run")
    sub.add_argument("--base", help="also compare with this run")
    sub.add_argument("--out")
    add("gate", cmd_gate, "pass or fail a run against the agreed limits", "held_out", True).add_argument("run")
    add("baseline", cmd_baseline, "make a run the baseline").add_argument("run")
    sub = add("monitor", cmd_monitor, "compare two periods of production logs", json_output=True)
    sub.add_argument("before")
    sub.add_argument("after")
    sub = add("corpus", cmd_corpus, "lint documents, or detect changes since indexing")
    sub.add_argument("action", choices=["lint", "snapshot", "check"])
    sub.add_argument("folder", nargs="?")
    sub = add("chunks", cmd_chunks, "check an exported index: rows of id and text")
    sub.add_argument("file")
    sub.add_argument("--max-chars", type=count, default=8000)
    sub = add("learn", cmd_learn, "save or list what was learned")
    sub.add_argument("action", choices=["add", "list"])
    for option in ("--key", "--text", "--evidence"):
        sub.add_argument(option)
    sub = add("guard", cmd_guard, "used by the hooks: protect the files that decide pass or fail")
    sub.add_argument("--check", action="store_true", help="run by the assistant: is the guard on in this session?")
    return parser


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = build_parser().parse_args(argv)
    try:
        return args.function(args, Path(args.root).resolve() / HOME)
    except (InputError, OSError, UnicodeDecodeError) as error:
        sys.stdout.flush()
        print(f"groundwork: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("groundwork: stopped", file=sys.stderr)
        return 130
