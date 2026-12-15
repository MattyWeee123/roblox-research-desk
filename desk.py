#!/usr/bin/env python3
"""Start a chart screen and record live, agent-reported research checkpoints."""
import argparse
import html
import json
import sys
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import dashboard
import screen
import tracker

DATA = Path(__file__).resolve().parent / ".desk"


def collect_run(data, rid, fresh=False):
    with tracker.lock(data / "collector.lock", blocking=False):
        run = tracker.read(data, rid)
        if run["queue"]:
            if fresh:
                raise ValueError("This run already has a verified shortlist. Its snapshot is locked.")
            tracker.validate_earnings(data, run["queue"], run["date"])
            tracker.validate_review_tasks(run)
            return run["queue"]
        if run["date"] != tracker.local_day():
            raise ValueError("Use start to collect today's data.")
        last, summary = "validate", ""

        def update(key, status, note):
            nonlocal last, summary
            last = key
            if key == "shortlist" and status == "done":
                summary = note
                return
            if key == "compare":
                recovery = "Check the prior snapshot and chart definitions before retrying. Keep changed definitions separate."
            elif key == "shortlist":
                recovery = "Check Top Earning coverage and local storage, then run python3 desk.py start."
            else:
                recovery = "Check chart access and filters, then run python3 desk.py start --fresh."
            tracker.mark(data, rid, key, status, worker="Chart collector", machine=True,
                         note=note[:400], recovery=recovery if status == "failed" else "")

        try:
            selection = screen.collect(data / screen.METHOD, update, reuse=not fresh)
            tracker.mark(data, rid, "shortlist", "done", worker="Chart collector", machine=True,
                         note=summary, selection=selection)
            return selection
        except (Exception, KeyboardInterrupt) as exc:
            if tracker.tasks(tracker.read(data, rid))[last]["status"] != "failed":
                update(last, "failed", str(exc) or "Collection interrupted.")
            raise


def show_status(data, rid):
    state = tracker.state(data, rid)["run"]
    if not state:
        print("No runs yet. Use python3 desk.py start.")
        return
    print(f"{state['id']}  {state['status']}  {state['progress']}%")
    if state.get("decision") == "hold":
        print("No game recommendation · no verified viral subject")
    for s in state["stages"]:
        print(f"{s['title']} ({s['status']})")
        for t in s["tasks"]:
            print(f"  {t['id']:18} {t['status']:9} {t['title']}", end="")
            if t["worker"]:
                print(f" · {t['worker']}", end="")
            print()
            if tracker.VIDEO.fullmatch(t["id"]) and t["status"] == "done":
                print("   ", t["source"])
            if t["id"] in {"format", "subject", "fit"} and t["status"] == "done":
                print("   ", t["note"], (t.get("receipt") or {}).get("name", ""))
            if t["status"] in {"failed", "waiting", "skipped"}:
                print("   ", t["note"], t["recovery"] or "")


def source_index(data, rid):
    """Print a dated Markdown index of the actual review receipts, including gaps."""
    run = tracker.read(data, rid)
    selection = run["queue"]
    if not selection:
        raise ValueError("The chart has not been collected.")
    tracker.validate_earnings(data, selection, run["date"])
    tracker.validate_review_tasks(run)
    tasks = tracker.tasks(run)

    def label(s):
        return html.escape(s).replace("|", "&#124;").replace("[", "&#91;").replace("]", "&#93;").replace("\n", " ")

    rows, count, covered, earlier = [], 0, 0, 0
    for entry in selection["queue"]:
        i, links, completed = entry["rank"], [], 0
        for n in range(1, 4):
            task = tasks[f"g{i}.v{n}"]
            if task["status"] != "done":
                links.append(label(task["status"] + " " + (task["note"] or "")))
                continue
            completed += 1
            earlier += int(task["finished"] < run["started"])
            video = tracker.video_id(task["source"])
            seconds = parse_qs(urlsplit(task["source"]).query)["t"][0].rstrip("s")
            links.append(f'[{label(task["note"])}](https://www.youtube.com/watch?v={video}&t={seconds}s)')
        count += completed
        covered += int(completed == 3)
        name = f'[{label(entry["game"])}]({entry["url"]})'
        rows.append(f'| {i} | {name} | ' + ' | '.join(links) + ' |')
    chart = tasks["chart.all.E"]["source"]
    trends = []
    if "subject" in tasks:
        trends = ["", "## Trend coverage", "",
                  "| Check | State | Evidence or gap |", "| --- | --- | --- |"]
        for key in (k for k in tasks if k.startswith("trend.") or k in {"format", "subject"}):
            task = tasks[key]
            title = label(task["title"])
            if task["source"]:
                link = quote(task["source"], safe=":/?&=+%#@-,._~")
                title = f"[{title}]({link})"
            note = label(task["note"] or "")
            if key == "format" and task.get("receipt"):
                r = task["receipt"]
                previous, current = (r.get(k) for k in ("creators_prev_7d", "creators_7d"))
                counts = " → ".join(str(n) if n is not None else "?" for n in (previous, current))
                note += (f' · {label(r["name"])} · weekly creators {counts} · '
                         f'{r["creator_count"]} Roblox creators · {r["above_baseline"]}/{r["compared"]} clips above baseline')
                for n, link in enumerate(r["links"], 1):
                    note += f' · [clip {n}]({quote(link, safe=":/@-._~")})'
            if key == "subject" and task.get("receipt"):
                r = task["receipt"]
                note += (f' · {label(r["name"])} · {r["source_date"]} · {r["status"]}'
                         f' · {r["creator_count"]} independent ' +
                         ('creators' if r.get("basis") == "culture" else 'Roblox creators'))
                if r.get("basis") == "culture":
                    note += ' · communities ' + label(", ".join(r["communities"]))
                    note += ' · ' + label(", ".join(f"{k} {v:,} views" for k,v in r["platform_views"].items()))
                    if r.get("growth"):
                        g = r["growth"]
                        note += f' · {g["metric"]} {g["previous"]} → {g["current"]}'
                if "views_per_hour" in r:
                    note += f' · {r["views_per_hour"]} views/hour at {r["updated_at"]}'
                elif "creators_7d" in r:
                    note += f' · weekly creators {r["creators_prev_7d"]} → {r["creators_7d"]}'
                for post in r["posts"]:
                    note += f' · [{label(post["creator"])} · {post["date"]}]({quote(post["url"], safe=":/@-._~")})'
                for reason in r["reasons"]:
                    note += " · " + label(reason)
            trends.append(f'| {title} | {task["status"]} | {note} |')
        if run.get("decision") == "hold":
            trends.extend(["", "**No game recommendation.** No viral subject passed verification."])
    return "\n".join([
        f'# Roblox Top Earning · {run["date"]}',
        "",
        f'[Worldwide, all devices and ages]({chart}) · Snapshot taken {selection["fetched"]}.',
        'The chart link opens the live list. This table preserves the ranks at collection.',
        "",
        f'**{covered}/{screen.SIZE} games with three reviews · {count}/{screen.SIZE * 3} linked transcripts**',
        "",
        f'{earlier} reviews carried over from earlier work.' if earlier else "",
        'Upload ages are relative to the study date. Each video link opens the cited passage.',
        'Some creators appear across several games. Auto-generated captions may contain errors.',
        "",
        "| Rank | Game | Source 1 | Source 2 | Source 3 |",
        "| ---: | --- | --- | --- | --- |",
        *rows,
        *trends,
    ])


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", type=Path, default=DATA, help="Isolate a separate test run or workspace")
    commands = p.add_subparsers(dest="command", required=True)
    for name in ["start", "view", "serve"]:
        sub = commands.add_parser(name)
        sub.add_argument("--port", type=int, default=8765)
        if name != "serve":
            sub.add_argument("--open", action="store_true", help="Open the local dashboard in your browser")
        if name == "start":
            sub.add_argument("--fresh", action="store_true", help="Recover from invalid same-day chart data")
            sub.add_argument("--label", help="Short name for a new run")
    commands.add_parser("status").add_argument("run", nargs="?")
    commands.add_parser("queue").add_argument("run")
    commands.add_parser("sources").add_argument("run")
    for name in ("format", "subject"):
        sub = commands.add_parser(name, help=f"Check a {name} and matching posts from JSON on stdin")
        sub.add_argument("run")
        sub.add_argument("--worker", default="Coordinator")
        sub.add_argument("--preview", action="store_true", help="Inspect the evidence without saving a receipt")
    sub = commands.add_parser("principles", help="Compare independent evidence supplied as JSON on stdin")
    sub.add_argument("run")
    sub.add_argument("--worker", default="Coordinator")
    sub.add_argument("--preview", action="store_true", help="Analyze without recording a checkpoint")
    sub = commands.add_parser("mark")
    sub.add_argument("run")
    sub.add_argument("task")
    sub.add_argument("status", choices=sorted(tracker.STATES))
    sub.add_argument("--takeover", action="store_true", help="Reassign abandoned work with a reason")
    for arg in ["worker", "note", "source", "recovery"]:
        sub.add_argument("--" + arg, default=argparse.SUPPRESS)
    sub = commands.add_parser("finish")
    sub.add_argument("run")
    sub.add_argument("--worker", default="Coordinator", help="Worker holding the report task")
    sub.add_argument("--report", type=Path, help="Also store a user-requested Markdown copy locally")
    return p


def execute(args):
    data = args.data_dir.resolve()
    data.mkdir(parents=True, exist_ok=True, mode=0o700)
    if args.command == "serve":
        dashboard.serve(args.port, data)
    elif args.command in {"start", "view"}:
        with tracker.lock(data / "dashboard.lock"):
            url = dashboard.ensure_server(args.port, data)
        print(url, flush=True)
        if args.command == "start":
            rid = tracker.create(data, args.label)
            print("Run", rid, flush=True)
        if args.open:
            webbrowser.open(url)
        if args.command == "start":
            queue = collect_run(data, rid, args.fresh)
            current = tracker.read(data, rid)
            if current["finished"]:
                print("Already finished today.")
                return
            print(f"{queue['unique']} games screened. See python3 desk.py queue {rid} for ranks.")
            for i, game in enumerate(queue["queue"], 1):
                print(f"g{i}  {game['game']} · {game['role']} · {game['url']}")
            print("Ready for agent research. Follow AGENTS.md and check status before assigning work.")
    elif args.command == "status":
        show_status(data, args.run)
    elif args.command == "sources":
        print(source_index(data, args.run))
    elif args.command in {"format", "subject"}:
        import evidence
        import format_evidence
        import subject_evidence
        review = evidence.read(sys.stdin)
        if args.preview:
            checker = subject_evidence if args.command == "subject" else format_evidence
            result = checker.analyze(tracker.read(data, args.run), review)
        else:
            result = tracker.mark(data, args.run, args.command, "done", worker=args.worker,
                                  **{args.command + "_review": review})
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.command == "principles":
        import evidence
        readings = evidence.read(sys.stdin)
        if args.preview:
            run = tracker.read(data, args.run)
            if not run["queue"]:
                raise ValueError("Collect a verified chart first.")
            tracker.validate_earnings(data, run["queue"], run["date"])
            tracker.validate_review_tasks(run)
            results = evidence.analyze(run, readings)
        else:
            results = tracker.mark(data, args.run, "principles", "done", worker=args.worker, readings=readings)
        print(json.dumps(results, ensure_ascii=False, indent=2))
    elif args.command == "queue":
        queue = tracker.read(data, args.run)["queue"]
        if not queue:
            raise ValueError("Chart selection has not completed.")
        print(json.dumps(queue, ensure_ascii=False, indent=1))
    elif args.command == "mark":
        options = {k: v for k, v in vars(args).items() if k in ("worker", "note", "source", "recovery", "takeover")}
        tracker.mark(data, args.run, args.task, args.status, **options)
        print(args.task, args.status)
    elif args.command == "finish":
        content = ""
        if args.report:
            content = args.report.read_text(encoding="utf-8")
            if not content.strip() or len(content) > 100000:
                raise ValueError("Use a nonempty Markdown brief under 100,000 characters.")
        held = tracker.read(data, args.run).get("decision") == "hold"
        note = "Brief ready. See the local report." if content else "Brief ready in the research chat."
        tracker.mark(data, args.run, "report", "done", report=content, worker=args.worker,
                     note="Evidence report only. No game recommendation." if held else note)
        print(args.run, tracker.state(data, args.run)["run"]["status"])


if __name__ == "__main__":
    args = parser().parse_args()
    try:
        execute(args)
    except (KeyError, ValueError, RuntimeError, OSError, TypeError) as error:
        sys.exit(f"Research Desk: {error}")
    except KeyboardInterrupt:
        sys.exit("Stopped.")
