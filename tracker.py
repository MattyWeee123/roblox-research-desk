"""Local, atomic run state shared by the coordinator, workers and read-only UI."""
import fcntl
import json
import os
import re
import secrets
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from plan import plan
from screen import LOCAL, METHOD, SIZE

RUN_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{4}")
VIDEO = re.compile(r"g[1-9][0-9]*\.v[1-3]")
TERMINAL = {"done", "skipped"}
STATES = TERMINAL | {"running", "waiting", "failed"}
URL_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
WORKFLOW = "manual-culture-v6"
CONCEPT_TASKS = ("apply", "fit", "proposal", "evaluation")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def local_day():
    return datetime.now(LOCAL).date().isoformat()


def run_folder(data, rid):
    if not isinstance(rid, str) or not RUN_ID.fullmatch(rid):
        raise KeyError("Invalid run ID")
    return data / "runs" / rid


@contextmanager
def lock(path, blocking=True):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open("a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            raise ValueError("A collector is already running. Check the live dashboard.") from None
        yield


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def read(data, rid):
    try:
        return json.loads((run_folder(data, rid) / "state.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise KeyError("Unknown run") from None


def save(data, run):
    path = run_folder(data, run["id"]) / "state.json"
    atomic_write(path, json.dumps(run, ensure_ascii=False, separators=(",", ":")))


def ids(data):
    return sorted((p.parent.name for p in (data / "runs").glob("*/state.json")
                   if RUN_ID.fullmatch(p.parent.name)), reverse=True)


def tasks(run):
    return {t["id"]: t for s in run["stages"] for t in s["tasks"]}


def event(run, key, status, text, worker):
    run["updated"] = now()
    run["events"].append(dict(time=run["updated"], task=key, status=status,
                              message=text, worker=worker))


def create(data, label=None):
    with lock(data / "create.lock"):
        previous = None
        for rid in ids(data):
            candidate = read(data, rid)
            if candidate["date"] == local_day() and candidate.get("method") == METHOD:
                if candidate.get("workflow") == WORKFLOW and not candidate["finished"]:
                    return rid
                if previous is None and candidate.get("queue"):
                    previous = candidate
        start = datetime.now(timezone.utc)
        rid = start.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)
        label = label or start.astimezone(LOCAL).strftime("Top Earning · %b %d · Cultural trends")
        run = dict(id=rid, method=METHOD, workflow=WORKFLOW, date=local_day(), label=label, started=now(), finished=None,
                   events=[], stages=plan(), queue=None, report=False)
        event(run, None, "running", "Research run created", "Coordinator")
        if previous:
            # Migrate verified facts only. The old report, notes and rankings remain history.
            validate_earnings(data, previous["queue"], run["date"])
            validate_review_tasks(previous)
            run["queue"] = previous["queue"]
            run["stages"] = plan(run["queue"]["queue"])
            old = tasks(previous)
            reuse = (previous.get("workflow") in (WORKFLOW, "viral-subject-v5")
                     and bool(previous["finished"]) and all(
                         old.get(k, {}).get("status") == "done"
                         for k in [t["id"] for section in run["stages"][:3] for t in section["tasks"]]
                         + ["audit", "principles", "framework"]))
            run["parent"] = previous["id"]
            for stage in run["stages"][:3]:
                for task in stage["tasks"]:
                    key = task["id"]
                    if old[key]["status"] == "done" and (reuse or not key.endswith(".note")):
                        for field in ("status", "source", "worker", "started", "updated", "finished", "note"):
                            task[field] = old[key][field]
            if reuse:
                for section in run["stages"][:3]:
                    section["title"] = "Reused · " + section["title"]
                for key in ("audit", "principles", "framework"):
                    new = tasks(run)[key]
                    for field in ("status", "source", "worker", "started", "updated", "finished", "note"):
                        new[field] = old[key][field]
                    new["title"] = "Reused · " + new["title"]
            detail = "Reused 150 reviews and completed loop checks." if reuse else "Recheck loops."
            event(run, None, "running", f"Same-day chart and source receipts from {previous['id']}. {detail}", "Coordinator")
        save(data, run)
        return rid


@contextmanager
def edit(data, rid):
    with lock(run_folder(data, rid) / "write.lock"):
        run = read(data, rid)
        if run["finished"]:
            raise ValueError("This run is closed.")
        yield run
        save(data, run)


def video_id(url):
    parsed = urlsplit(url)
    path = parsed.path.strip("/").split("/")
    if parsed.hostname not in URL_HOSTS:
        raise ValueError("A reviewed video requires a YouTube link.")
    if parsed.hostname == "youtu.be":
        vid = path[0]
    elif path[0] in ("shorts", "live", "embed") and len(path) == 2:
        vid = path[1]
    else:
        vid = parse_qs(parsed.query).get("v", [""])[0] if path == ["watch"] else ""
    if not re.fullmatch(r"[-_a-zA-Z0-9]{11}", vid):
        raise ValueError("Supply a link to a specific YouTube video.")
    if not re.fullmatch(r"[0-9]+s?", parse_qs(parsed.query).get("t", [""])[0]):
        raise ValueError("Link to the reviewed passage with a timestamp, e.g. t=42s.")
    return vid


def creator(note):
    channel, _, age = (note or "").partition("·")
    if not channel.strip() or not age.strip():
        raise ValueError("Use --note 'Creator · upload date or age · timestamp'.")
    return channel.strip().casefold()


def prerequisites(run, key):
    """Only gate real dependencies. Trend work and disjoint games can overlap."""
    stages = run["stages"]
    stage_id = next(s["id"] for s in stages if any(t["id"] == key for t in s["tasks"]))
    if stage_id == "games":
        game, kind = key.split(".")
        return [] if kind == "verify" else (
            [game + ".verify"] + ([f"{game}.v{i}" for i in range(1, 4)] if kind == "note" else []))
    if stage_id == "trends" and any(t["id"] == "trend.formats" for t in stages[3]["tasks"]):
        if key in {"trend.formats", "trend.roblox"}:
            return []
        if key == "trend.topics":
            return ["trend.formats"]
        return ["trend.formats", "trend.topics"]
    if stage_id == "synthesis":
        before = [t["id"] for t in stages[2]["tasks"]]
        order = [t["id"] for t in stages[4]["tasks"]]
        if key in {"subject", "format"} or "format" not in order:
            before += [t["id"] for t in stages[3]["tasks"]]
        return before + order[:order.index(key)]
    if stage_id == "brief":
        order = [t["id"] for t in stages[-1]["tasks"]]
        return [stages[4]["tasks"][-1]["id"]] + order[:order.index(key)]
    return []


def validate_earnings(data, selection, expected_date):
    """Verify rank-to-universe alignment against the frozen chart, independent of the queue."""
    from screen import _validate, shortlist
    if selection.get("method") != METHOD or selection.get("as_of_ET") != expected_date:
        raise ValueError("Expected the worldwide Top Earning method and this run's snapshot date.")
    day = datetime.fromisoformat(expected_date).date()
    snapshot = json.loads((data / METHOD / f"{day}.json").read_text(encoding="utf-8"))
    _validate(snapshot, day)
    official = shortlist(snapshot)
    rows = selection.get("queue") or []
    if (selection.get("unique") != SIZE or len(rows) != SIZE or
            any(any(actual.get(k) != v for k, v in expected.items())
                for actual, expected in zip(rows, official["queue"]))):
        raise ValueError("Expected the complete worldwide Top Earning list in published rank order.")


def validate_review_tasks(run):
    expected = [t["id"] for t in plan(run["queue"]["queue"])[2]["tasks"]]
    if [t["id"] for t in run["stages"][2]["tasks"]] != expected:
        raise ValueError("The task list must cover all 50 games and all 150 reviews.")
    seen, creators = set(), set()
    for key, t in tasks(run).items():
        if VIDEO.fullmatch(key) and t["status"] == "done":
            vid = video_id(t["source"] or "")
            who = key.split(".")[0], creator(t.get("note"))
            if who in creators or vid in seen:
                raise ValueError(f"Check the creator note and distinct source for {key}.")
            seen.add(vid)
            creators.add(who)


def mark(data, rid, key, status, *, worker="Coordinator", note="", source=None,
         recovery="", machine=False, selection=None, report=None, takeover=False, readings=None,
         format_review=None, subject_review=None):
    if status not in STATES:
        raise ValueError("Unknown task status")
    note, worker, recovery = note.strip(), worker.strip(), recovery.strip()
    if not worker or len(worker) > 60 or len(note) > 400 or len(recovery) > 400:
        raise ValueError("Use a short worker name (1–60 characters) and notes of at most 400 characters.")
    if source:
        url = urlsplit(source)
        if url.scheme not in ("http", "https") or not url.hostname or url.username or len(source) > 1500:
            raise ValueError("Use a public HTTP(S) link without credentials.")
    if status in {"waiting", "failed", "skipped"} and not note:
        raise ValueError("Explain the blocker or missing evidence with --note.")
    if status == "failed" and not recovery:
        raise ValueError("Supply a next step with --recovery.")
    results = None
    with edit(data, rid) as run:
        all_tasks = tasks(run)
        if key not in all_tasks:
            raise KeyError(f"Unknown task {key}")
        t = all_tasks[key]
        require_subject = run.get("workflow") in (WORKFLOW, "viral-subject-v5")
        if require_subject and key in CONCEPT_TASKS:
            subject = all_tasks["subject"]
            if subject["status"] == "done" and (subject["note"] != "verified"
                    or not subject.get("receipt") or run.get("decision") == "hold"):
                raise ValueError("No verified viral subject. Finish the evidence report without a game.")
        if not machine:
            if not run["queue"] or key.startswith("chart.") or key in {"validate", "compare", "shortlist"}:
                raise ValueError("Use the chart collector for this step.")
            if t["status"] == "running" and t["worker"] != worker:
                if not (takeover and status == "running" and note):
                    raise ValueError(f"Already assigned to {t['worker']}. Check its status first.")
            if t["status"] == "done":
                raise ValueError("This step is already complete.")
            if key == "report" and status == "done" and report is None:
                raise ValueError("Use finish to close the run.")
            if status == "skipped" and not (VIDEO.fullmatch(key) or key.startswith("trend.")):
                raise ValueError("Only missing video or trend evidence may be skipped.")
            if t["status"] == "skipped":
                dependent = key.split(".")[0] + ".note"
                if key.startswith("trend."):
                    dependent = next((k for k in all_tasks if k in {"subject", "format"}), "audit")
                    if "trend.formats" in all_tasks:
                        for other in run["stages"][3]["tasks"]:
                            if other["status"] != "pending" and key in prerequisites(run, other["id"]):
                                raise ValueError("Evidence is locked after downstream reviews start.")
                if all_tasks[dependent]["status"] != "pending":
                    raise ValueError(f"Evidence is locked after {dependent} starts.")
            missing = [k for k in prerequisites(run, key) if all_tasks[k]["status"] not in TERMINAL]
            if missing:
                raise ValueError("Resolve first: " + ", ".join(missing))
            if status == "done" and key.startswith("trend.") and (not source or not note):
                raise ValueError("Link a public trend source and document coverage, or mark missing evidence skipped.")
            if key == "format" and status == "done" and "trend.formats" in all_tasks:
                if format_review is None:
                    if note != "unverified" or all_tasks["trend.formats"]["status"] == "done":
                        raise ValueError("Use desk.py format with the observed format and evidence.")
                else:
                    from format_evidence import analyze
                    results = analyze(run, format_review)
                    note, source = results["status"], results["source"]
                    t["receipt"] = results["receipt"]
            if key == "subject" and status == "done" and require_subject:
                if subject_review is None:
                    if note != "unverified":
                        raise ValueError("Use desk.py subject with a public source and cross-community evidence.")
                else:
                    from subject_evidence import analyze
                    results = analyze(run, subject_review)
                    note, source = results["status"], results["source"]
                    t["receipt"] = results["receipt"]
            if status == "done" and key in {"subject", "format"} and "subject" in all_tasks:
                if note not in {"verified", "unverified"} or (note == "verified" and not source):
                    raise ValueError("Use --note verified with a public source, or --note unverified.")
                if note == "verified" and not any(
                        all_tasks["trend." + platform]["status"] == "done"
                        for platform in ("tiktok", "youtube", "instagram")):
                    raise ValueError("Verification requires social evidence beyond Roblox charts.")
            if key == "fit" and status == "done":
                if note not in {"tool", "routing", "counter"}:
                    raise ValueError("Select exactly one decision using --note tool, routing or counter.")
                if note != "tool" and (not source or any(
                        all_tasks[k]["note"] != "verified" for k in ("subject", "format"))):
                    raise ValueError("An exception needs a verified subject and format plus a public example. Otherwise use tool.")
            if key == "principles" and status == "done":
                from evidence import analyze
                validate_earnings(data, run["queue"], run["date"])
                validate_review_tasks(run)
                results = analyze(run, readings)
                note = f"Compared two readings of all {SIZE} ranks for each of {len(results)} candidate principles."
            if status == "done" and VIDEO.fullmatch(key):
                vid = video_id(source or "")
                channel = creator(note)
                for other_key, other in all_tasks.items():
                    if not VIDEO.fullmatch(other_key) or other["status"] != "done":
                        continue
                    if video_id(other["source"]) == vid:
                        raise ValueError(f"Already reviewed as {other_key}. Find an independent source.")
                    if other_key.split(".")[0] == key.split(".")[0] and creator(other["note"]) == channel:
                        raise ValueError(f"Same creator as {other_key}. Find an independent source.")
        stamp = now()
        if not t["started"] or t["status"] in ("failed", "skipped", "waiting"):
            t["started"] = stamp
        t.update(status=status, updated=stamp, worker=worker,
                 finished=stamp if status in TERMINAL else None,
                 note=note or None, error=note if status == "failed" else None,
                 recovery=recovery or None, source=source or t["source"])
        if selection is not None:
            validate_earnings(data, selection, run["date"])
            run["queue"] = selection
            run["stages"][2] = plan(selection["queue"])[2]
        if report is not None:
            validate_earnings(data, run["queue"], run["date"])
            validate_review_tasks(run)
            if any(v["status"] not in TERMINAL for v in tasks(run).values()):
                raise ValueError("Resolve all outstanding tasks before closing the run.")
            if report:
                atomic_write(run_folder(data, rid) / "report.md", report)
                run["report"] = True
            run["finished"] = stamp
        event(run, key, status, note or t["title"], worker)
        if require_subject and key == "subject" and status == "done" and note == "unverified":
            run["decision"] = "hold"
            reason = "No verified viral subject. Research only for this run."
            for skipped in CONCEPT_TASKS:
                all_tasks[skipped].update(status="skipped", note=reason, worker=worker,
                                          updated=stamp, finished=stamp)
                event(run, skipped, "skipped", reason, worker)
    return results


def indicator(items, overall=False):
    states = {t["status"] for t in items}
    if states <= TERMINAL:
        return "partial" if "skipped" in states else "done"
    if "failed" in states:
        return "failed"
    if "running" in states:
        return "running"
    return "waiting" if overall or states != {"pending"} else "pending"


def remaining(t, at):
    if t["status"] in TERMINAL:
        return 0
    if t["status"] != "running":
        return t["estimate"]
    elapsed = (at - datetime.fromisoformat(t["started"])).total_seconds()
    return max(1, round(t["estimate"] - elapsed)) if elapsed < t["estimate"] else None


def stage_time(s):
    if s["id"] == "trends" and any(t["id"] == "trend.formats" for t in s["tasks"]):
        eta = {t["id"]: t["eta"] for t in s["tasks"]}
        if None in eta.values():
            return None
        return max(eta["trend.roblox"], eta["trend.formats"] + eta["trend.topics"] +
                   max(eta["trend." + p] for p in ("tiktok", "instagram", "youtube")))
    if any(t["eta"] is None for t in s["tasks"]):
        return None
    if s["id"] in {"games", "trends"}:
        # Each game is serial within a worker. Forecast up to three workers in parallel.
        jobs = {}
        for t in s["tasks"]:
            name = t["id"].split(".")[0] if s["id"] == "games" else t["id"]
            jobs[name] = jobs.get(name, 0) + t["eta"]
        loads = [0] * 3
        for cost in sorted(jobs.values(), reverse=True):
            loads[loads.index(min(loads))] += cost
        return max(loads)
    return sum(t["eta"] for t in s["tasks"])


def progress(items):
    return 100 * sum(t["status"] == "done" for t in items) // len(items)


def state(data, run_id=None):
    runs, selected = [], None
    for rid in ids(data):
        r = read(data, rid)
        r["status"] = indicator(tasks(r).values(), overall=True)
        if r.get("finished") and r["status"] != "done":
            r["status"] = "partial"
        runs.append({k: r[k] for k in ("id", "label", "status", "started")})
        if rid == run_id or (run_id is None and selected is None):
            selected = r
    if run_id is not None and selected is None:
        raise KeyError("Unknown run")
    if selected:
        r, at = selected, datetime.now(timezone.utc)
        for s in r["stages"]:
            rows = s["tasks"]
            for t in rows:
                t["eta"] = remaining(t, at)
            s["started"] = min((t["started"] for t in rows if t["started"]), default=None)
            s["finished"] = max(t["finished"] for t in rows) if all(t["finished"] for t in rows) else None
            s.update(status=indicator(rows), progress=progress(rows), eta=stage_time(s))
        by_id = tasks(r)
        r["progress"] = progress(by_id.values())
        estimates = [s["eta"] for s in r["stages"]]
        r["eta"] = sum(estimates) if None not in estimates else None
        queue = r.pop("queue") or {}
        expected = len(queue.get("queue", []))
        covered = sum(all(by_id[f"g{i}.v{j}"]["status"] == "done" for j in (1,2,3))
                      for i in range(1,expected+1))
        r["metrics"] = dict(covered=covered, target=expected * 3, games=queue.get("unique", 0), references=len(queue.get("queue", [])),
                            charts=sum(k.startswith("chart.") and t["status"] == "done" for k,t in by_id.items()),
                            transcripts=sum(bool(VIDEO.fullmatch(k)) and t["status"] == "done" for k,t in by_id.items()))
    return dict(runs=runs, run=selected)
