"""One self-contained HTML page for a run. No scripts and no outside links."""

import json
from html import escape

from .files import METRICS
from .scoring import STAGES

STYLE = """
:root{color-scheme:light dark;--line:#8884;--soft:#8881;--bad:#c0392b;--good:#1e8449}
@media(prefers-color-scheme:dark){:root{--bad:#ff8a7a;--good:#7bd99a}}
body{font:16px/1.5 system-ui,sans-serif;max-width:62rem;margin:2rem auto;padding:0 1rem}
h1{font-size:1.6rem;margin-bottom:.2rem}h2{font-size:1.2rem;margin-top:2.2rem}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:.35rem .7rem;border-bottom:1px solid var(--line);vertical-align:top}
.n{text-align:right;font-variant-numeric:tabular-nums}.bad{color:var(--bad)}.good{color:var(--good)}
details{border:1px solid var(--line);border-radius:6px;margin:.5rem 0;padding:.5rem .8rem}
summary{cursor:pointer}dt{font-weight:600;margin-top:.5rem}dd{margin:0;overflow-wrap:anywhere;white-space:pre-wrap}
"""


def table(head, rows):
    cells = "".join(f'<th{"" if i == 0 else " class=n"}>{escape(h)}</th>' for i, h in enumerate(head))
    body = "".join("<tr>" + "".join(
        f'<td{"" if i == 0 else " class=n"}>{c}</td>' for i, c in enumerate(row)) + "</tr>" for row in rows)
    return f'<div class=wrap><table><thead><tr>{cells}</tr></thead><tbody>{body}</tbody></table></div>'


def limit_text(limit):
    return " and ".join(f"{'at least' if k == 'min' else 'at most'} {v:g}" for k, v in limit.items())


def render(name, split, goldens, run, cases, summary, slices, groups, compared, meta, config, show):
    # Questions, answers and sources come from outside, so everything goes through escape().
    ok = len(groups.get("ok", []))
    parts = [f"<h1>RAG run: {escape(name)}</h1>",
             f"<p>{ok} of {len(goldens)} <em>{escape(split)}</em> questions are fully ok. k = {config['k']}."
             + (f" Started {escape(str(meta['started']))}." if meta.get("started") else "")
             + (f" Commit {escape(str(meta['commit'])[:12])}." if meta.get("commit") else "")
             + (" Made with uncommitted changes." if meta.get("uncommitted_changes") else "") + "</p>"]

    broken = [(s, ids) for s, ids in groups.items() if s != "ok"]
    if broken:
        parts += ["<h2>Where it broke first</h2>", table(["Stage", "Questions"], [
            (f"<strong>{escape(s.replace('_', ' '))}</strong><br>{escape(STAGES[s])}", len(ids)) for s, ids in broken])]

    rows = []
    for metric in METRICS:
        item, limit = summary[metric], config["gates"].get(metric)
        if not item["n"] and not limit:
            continue
        value = escape(show(item["mean"], metric))
        if limit:
            good = item["mean"] is not None and limit.get("min", -1e99) <= item["mean"] <= limit.get("max", 1e99)
            value = f'<span class={"good" if good else "bad"}>{value} {"✓" if good else "✗"}</span>'
        row = [escape(metric), value, item["n"], escape(limit_text(limit)) if limit else ""]
        if compared is not None:
            change = compared.get(metric)
            row.append(escape(f"{show(change['delta'], metric)} ({change['verdict']})") if change else "")
        rows.append(row)
    parts += ["<h2>Scores</h2>", table(
        ["Metric", "Value", "Questions", "Limit"] + (["Change"] if compared is not None else []), rows)]

    if slices:
        names = ["recall@k", "context_recall", "correct", "abstain_ok"]
        parts += ["<h2>By kind of question</h2>", table(["Tag", "Questions", *names], [
            [escape(tag), item["complete"]["n"], *(escape(show(item[n]["mean"])) for n in names)]
            for tag, item in slices.items()])]

    if broken:
        parts.append("<h2>Questions to look at</h2>")
    by_id = {g["id"]: g for g in goldens}
    for stage, ids in broken:
        for i in ids:
            row, golden = run.get(i, {}), by_id[i]
            facts = [
                ("Expected", golden.get("answer") if golden.get("answerable", True) else "Say that it cannot answer"),
                ("Answered", row.get("answer") or ("Declined" if row.get("abstained") else None)),
                ("Error", row.get("error")),
                ("Needed sources", ", ".join(golden.get("relevant", []))),
                ("Retrieved", ", ".join(row.get("retrieved", []))),
                ("Given to the model", ", ".join(row["context"]) if "context" in row else None),
                ("Cited", ", ".join(row.get("citations", []))),
                ("Steps", "\n".join(json.dumps(s, ensure_ascii=False) for s in row.get("steps", []))),
                ("Judge", row.get("judge", {}).get("correct_reason") or row.get("judge", {}).get("faithful_reason")),
            ]
            parts.append(f"<details><summary><strong>{escape(i)}</strong> ({escape(stage.replace('_', ' '))}): "
                         f"{escape(golden['question'])}</summary><dl>"
                         + "".join(f"<dt>{t}</dt><dd>{escape(str(v))}</dd>" for t, v in facts if v) + "</dl></details>")
    return (f'<!DOCTYPE html>\n<html lang=en><head><meta charset=utf-8>'
            f'<meta name=viewport content="width=device-width,initial-scale=1"><title>RAG run: {escape(name)}</title>'
            f"<style>{STYLE}</style></head><body>" + "\n".join(parts) + "</body></html>\n")
