#!/usr/bin/env python3
"""Start a chart screen and record live, agent-reported research checkpoints."""
import argparse
import json
import sys
import webbrowser
from pathlib import Path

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
                recovery = "Check genre coverage and local storage, then run python3 desk.py start."
            else:
                recovery = "Check chart access and filters, then run python3 desk.py start --fresh."
            tracker.mark(data, rid, key, status, worker="Chart collector", machine=True,
                         note=note[:400], recovery=recovery if status == "failed" else "")

        try:
            selection = screen.collect(data / "snapshots", update, reuse=not fresh)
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
    for s in state["stages"]:
        print(f"{s['title']} ({s['status']})")
        for t in s["tasks"]:
            print(f"  {t['id']:18} {t['status']:9} {t['title']}", end="")
            if t["worker"]:
                print(f" · {t['worker']}", end="")
            print()
            if tracker.VIDEO.fullmatch(t["id"]) and t["status"] == "done":
                print("   ", t["source"])
            if t["status"] in {"failed", "waiting", "skipped"}:
                print("   ", t["note"], t["recovery"] or "")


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
        tracker.mark(data, args.run, "report", "done", report=content, worker=args.worker,
                     note="Brief ready. See the local report." if content else "Brief ready in the research chat.")
        print(args.run, tracker.state(data, args.run)["run"]["status"])


if __name__ == "__main__":
    args = parser().parse_args()
    try:
        execute(args)
    except (KeyError, ValueError, RuntimeError, OSError, TypeError) as error:
        sys.exit(f"Research Desk: {error}")
    except KeyboardInterrupt:
        sys.exit("Stopped.")
