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

import salience
from plan import plan
from screen import LOCAL, METHOD, SIZE

WORKFLOW = salience.VERSION
SUBJECT_WORKFLOWS = {WORKFLOW, salience.REVIEWER_PICK, salience.ARCHIVE, salience.SOCIAL_ONLY, salience.PREVIOUS, "manual-culture-v7", "manual-culture-v6", "viral-subject-v5"}
TREND_CHARTS = {"https://virlo.ai/data/trending-hashtags", "https://virlo.ai/data/best-hashtags-for-instagram"}
RUN_ID = re.compile(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{4}")
VIDEO = re.compile(r"g[1-9][0-9]*\.v[1-3]")
TERMINAL = {"done", "skipped"}
STATES = TERMINAL | {"running", "waiting", "failed"}
URL_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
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
            reuse = (previous.get("workflow") == WORKFLOW
                     and old.get("principles", {}).get("receipt")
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
                        if VIDEO.fullmatch(key):
                            task["receipt"] = caption_receipt(task["source"])
                        elif reuse and key.endswith(".note") and old[key].get("receipt"):
                            task["receipt"] = old[key]["receipt"]
            if reuse:
                for section in run["stages"][:3]:
                    section["title"] = "Reused · " + section["title"]
                for key in ("audit", "principles", "framework"):
                    new = tasks(run)[key]
                    for field in ("status", "source", "worker", "started", "updated", "finished", "note"):
                        new[field] = old[key][field]
                    if key == "principles":
                        new["receipt"] = old[key]["receipt"]
                    new["title"] = "Reused · " + new["title"]
            detail = "Reused source receipts and coded comparisons." if reuse else "Recheck loops and principles."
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


def caption_receipt(source):
    from evidence import _moment
    vid = video_id(source)
    total = int(parse_qs(urlsplit(source).query)["t"][0].rstrip("s"))
    checks = {}
    url = _moment(vid, *divmod(total,60), checks)
    return {"video_id":vid,"seconds":total,"timestamp_check":checks[url]}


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
        # The two discovery steps follow the order stored with the study.
        # Earlier studies checked formats first and allowed a parallel chart check.
        if key == "trend.roblox":
            return []
        discovery = [t["id"] for t in stages[3]["tasks"] if t["id"] in {"trend.scan", "trend.search", "trend.activity", "trend.topics", "trend.formats"}]
        return discovery[:discovery.index(key)] if key in discovery else discovery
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


def lock_ranking(data, rid, candidates, *, worker="Coordinator", preview=False):
    """Freeze the reviewed Roblox universe before any paid or social stage."""
    import relative
    root = run_folder(data, rid) / "roblox"
    if preview:
        return relative.rank_roblox(root, candidates)
    with edit(data, rid) as run:
        steps = tasks(run)
        if run["workflow"] != WORKFLOW or "roblox_lock" in run:
            raise ValueError("Use an open study without an existing ranking lock.")
        if steps["trend.scan"]["status"] != "done" or steps["trend.search"]["status"] != "done":
            raise ValueError("Complete Roblox discovery and search first.")
        if any(t["status"] != "pending" for k,t in steps.items()
               if k in ("trend.topics", "trend.formats") or k in {"trend."+v for v in salience.PLATFORMS}):
            raise ValueError("Social review already started. Do not backdate a ranking lock.")
        result = relative.rank_roblox(root, candidates)
        if result["coverage"]["unresolved"]:
            raise ValueError("Unclassified literal matches. Use rank --preview and review the unresolved IDs.")
        if set(run.get("roblox_sources", {})) - {r["term"] for r in result["ranking"]}:
            raise ValueError("Include every Roblox search term in the inventory.")
        run["roblox_lock"] = dict(digest=result["digest"], candidates=candidates,
                                  selection=result["selection"], time=now())
        event(run, "trend.scan", "done", "Roblox order frozen. " + relative.describe(result["selection"]), worker)
        return result


def verify_lock(data, run):
    import relative
    proof = run.get("roblox_lock")
    if not proof:
        raise ValueError("Run desk.py rank with Roblox evidence before social validation.")
    result = relative.rank_roblox(run_folder(data, run["id"]) / "roblox", proof["candidates"])
    if result["digest"] != proof["digest"] or result["selection"] != proof["selection"]:
        raise ValueError("Roblox source, inventory or order changed after ranking.")
    return result


def check_validation(data, run, review):
    """Reject mismatched evidence before accepting a live validation receipt."""
    import relative
    import weekly_topics
    root = run_folder(data,run["id"])
    moments = relative.load(root / "roblox" / "discovery.json").get("charts",[])
    dates = [datetime.fromisoformat(c["at"]).date() for c in moments if c.get("at")]
    snapshots = {}
    for file in sorted((root / "weekly").glob("*.json")):
        raw = relative.load(file)
        item = weekly_topics.digest(raw["query"], raw["data"], datetime.fromisoformat(raw["observed"]))
        if item["term"] in snapshots:
            raise ValueError("Duplicate weekly topic receipt.")
        snapshots[item["term"]] = item
    if relative.keyed(review.get("weekly", [])) != snapshots:
        raise ValueError("Weekly data must reproduce all captured provider receipts.")
    social = review.get("social", {})
    pages = social.get("pages", {})
    if any(str(v.get("page")) not in pages for v in social.get("posts",[])):
        raise ValueError("Unlinked validation post.")
    for step, page in pages.items():
        if not re.fullmatch(r"[1-9][0-9]*",str(step)):
            raise ValueError("Use the recorded numeric Virlo step for each search page.")
        raw = relative.load(root / "validation" / f"{step}.json")
        if (page["platform"] != raw["platform"] or page["lead"] != raw["term"]
                or page["rows"] != len(raw["items"])):
            raise ValueError("Search page does not match its request.")
        posts = [v for v in social.get("posts", []) if str(v.get("page")) == str(step)]
        if len(posts) != page["active"]:
            raise ValueError("Unlinked post or mismatched page count.")
        urls = {r["url"]:r["published"] for r in raw["items"]}
        if dates:
            expected = {url for url,stamp in urls.items() if stamp and
                        1 <= (min(dates)-datetime.fromisoformat(stamp.replace("Z","+00:00")).date()).days <= 7}
            if expected - {v["url"] for v in posts}:
                raise ValueError("Missing in-window source review. Include excluded or uncertain posts.")
        for v in posts:
            if (v["term"] != raw["term"] or v["platform"] != raw["platform"] or v["url"] not in urls):
                raise ValueError("Post is outside its recorded page.")
            day = urls[v["url"]]
            if day:
                if v["date_origin"] != "initial" or day[:10] != v["date"]:
                    raise ValueError("Post date does not match the original provider date.")
            elif v["date_origin"] == "initial":
                raise ValueError("Recovered dates cannot be reported as initial.")
            elif v["date_origin"] == "supplemental":
                extra = str(v.get("date_step",""))
                if not re.fullmatch(r"[1-9][0-9]*",extra):
                    raise ValueError("Specify the supplemental date receipt.")
                support = relative.load(root / "validation" / (extra + ".json"))
                if not any(i["url"] == v["url"] and (i["published"] or "")[:10]==v["date"]
                           for i in support["items"]):
                    raise ValueError("Supplemental date is unsupported.")
            elif v["platform"] != "youtube":
                raise ValueError("YouTube date recovery applies only to Shorts.")


def check_subject(data, run, review):
    if run["workflow"] == WORKFLOW:
        from relative import analyze
        lock_data = run.get("roblox_lock")
        if not lock_data:
            raise ValueError("Use desk.py rank before validation.")
        if not isinstance(review, dict) or "candidates" in review:
            raise ValueError("Send only validation receipts. Roblox inputs are locked.")
        result = analyze(run_folder(data, run["id"]) / "roblox",
                         dict(review, candidates=lock_data["candidates"]), locked=lock_data["digest"])
        check_validation(data, run, review)
        return result
    if run["workflow"] == salience.REVIEWER_PICK:
        raise ValueError("This historical workflow cannot issue new recommendations.")
    from subject_evidence import analyze
    return analyze(run, review)


def mark(data, rid, key, status, *, worker="Coordinator", note="", source=None,
         recovery="", machine=False, selection=None, report=None, takeover=False, readings=None,
         format_review=None, subject_review=None, roblox_sources=None):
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
        require_subject = run.get("workflow") in SUBJECT_WORKFLOWS
        deterministic = run.get("workflow") == WORKFLOW
        if machine and key not in {"chart.all.E", "validate", "compare", "shortlist"} and not key.startswith("chart."):
            raise ValueError("Only chart collection uses machine transitions.")
        if require_subject and key in CONCEPT_TASKS:
            subject = all_tasks["subject"]
            if subject["status"] == "done" and (subject["note"] not in {"ranked", "reviewed", "verified"}
                    or not subject.get("receipt") or run.get("decision") == "hold"):
                raise ValueError("No subject comparison available for one game. Finish with the evidence report.")
            if deterministic and subject["status"] == "done":
                if not subject["receipt"]["selection"]["selected"]:
                    raise ValueError("A tied ranking cannot authorize a single-subject proposal.")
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
            if (deterministic and key in {"trend.topics", "trend.formats", "trend.tiktok",
                                         "trend.youtube", "trend.instagram"}
                    and status in {"running", "done"} and all_tasks["trend.scan"]["status"] == "done"
                    and all_tasks["trend.search"]["status"] == "done"):
                verify_lock(data, run)
            if deterministic and key == "trend.scan" and run.get("roblox_lock"):
                raise ValueError("The discovery snapshot is locked.")
            if status == "done" and key.startswith("trend.") and salience.allowed(run.get("workflow")):
                platform = salience.post_platform(source)
                if platform and platform not in salience.allowed(run.get("workflow")):
                    raise ValueError("This study accepts TikTok and Instagram Reels only.")
                if key in {"trend.scan", "trend.search", "trend.activity"}:
                    expected = {"trend.scan":"https://www.roblox.com/charts",
                                "trend.search":"https://www.roblox.com/discover",
                                "trend.activity":"https://statroblox.com/ai"}
                    if source != expected[key]:
                        raise ValueError("Use the Roblox collector for this step.")
                elif key in {"trend.formats", "trend.topics"}:
                    if not platform and source.rstrip("/") not in TREND_CHARTS:
                        raise ValueError("Link a TikTok video, Instagram Reel, YouTube Short or matching Virlo platform chart.")
                elif not platform or key != "trend." + platform:
                    raise ValueError("Link a post from the platform being checked, or skip with a reason.")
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
                    if note != "unverified" or (deterministic and run.get("roblox_lock")):
                        raise ValueError("Use desk.py subject with a public source and the full comparison.")
                else:
                    results = check_subject(data, run, subject_review)
                    if deterministic:
                        from relative import fingerprint
                        run["validation_input"] = subject_review
                        run["validation_digest"] = fingerprint(subject_review)
                    note, source = results["status"], results["source"]
                    t["receipt"] = results["receipt"]
            if status == "done" and key in {"subject", "format"} and "subject" in all_tasks:
                if note not in {"verified", "unverified", "ranked", "reviewed", "incomplete"} or (note in {"ranked", "reviewed", "verified"} and not source):
                    raise ValueError("Submit evidence using desk.py subject or desk.py format.")
                if note in {"verified", "reviewed"} and not any(
                        all_tasks.get("trend." + platform, {}).get("status") == "done"
                        for platform in salience.PLATFORMS):
                    raise ValueError("Verification requires social evidence from a completed platform review.")
            if key == "fit" and status == "done":
                if note not in {"tool", "routing", "counter"}:
                    raise ValueError("Select exactly one decision using --note tool, routing or counter.")
                if note != "tool" and (not source or any(
                        all_tasks[k]["note"] not in {"ranked", "reviewed", "verified"} for k in ("subject", "format"))):
                    raise ValueError("An exception needs a subject comparison and a measured format plus a public example. Otherwise use tool.")
            if key == "principles" and status == "done":
                from evidence import analyze
                validate_earnings(data, run["queue"], run["date"])
                validate_review_tasks(run)
                results = analyze(run, readings)
                if deterministic:
                    from relative import fingerprint
                    # Save coded source references for this run only. No lesson or model update.
                    t["receipt"] = {"comparisons":[dict(
                        criteria_sha256=fingerprint({k:v for k,v in rule.items() if k != "readings"}),
                        readings=rule["readings"], counts=analysis["counts"],
                        unconfirmed_cue_links=analysis["reviewer_supplied_times"])
                        for rule, analysis in zip(readings, results)]}
                note = f"Compared two readings of all {SIZE} ranks for each of {len(results)} candidate principles."
            if deterministic and status == "done" and key.endswith(".note"):
                labels = [part.strip() for part in note.split("→")]
                covered = [k for k,tv in all_tasks.items() if k.startswith(key.split(".")[0]+".v")
                           and tv["status"] == "done"]
                if covered and (len(labels) != 4 or not all(labels)):
                    raise ValueError("Give the observed action → feedback → retained change → next choice. Use unknown for gaps.")
                if covered and any(other["id"].endswith(".note") and other.get("note") == note
                                   for other in all_tasks.values() if other["status"] == "done"):
                    raise ValueError("Duplicate loop note. Cite the specific example for this game.")
                t["receipt"] = {"sources":[all_tasks[k]["source"] for k in covered], "kind":"reviewer observation"}
            if status == "done" and VIDEO.fullmatch(key):
                vid = video_id(source or "")
                channel = creator(note)
                if deterministic:
                    t["receipt"] = caption_receipt(source)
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
        if roblox_sources is not None:
            if key != "trend.search" or status != "done" or not isinstance(roblox_sources,dict):
                raise ValueError("Only a completed Roblox search may attach discovery links.")
            run["roblox_sources"] = roblox_sources
        if selection is not None:
            validate_earnings(data, selection, run["date"])
            run["queue"] = selection
            run["stages"][2] = plan(selection["queue"])[2]
        if report is not None:
            validate_earnings(data, run["queue"], run["date"])
            validate_review_tasks(run)
            if any(v["status"] not in TERMINAL for v in tasks(run).values()):
                raise ValueError("Resolve all outstanding tasks before closing the run.")
            if deterministic:
                from relative import render_report, fingerprint
                receipt = all_tasks["subject"].get("receipt")
                if receipt:
                    verify_lock(data, run)
                    validation = run["validation_input"]
                    if (fingerprint(validation) != run["validation_digest"] or
                            check_subject(data, run, validation)["receipt"] != receipt):
                        raise ValueError("Decision replay failed. Review the rank and validation evidence.")
                elif run.get("roblox_lock"):
                    raise ValueError("A locked ranking cannot be omitted from the report.")
                if report:
                    atomic_write(run_folder(data, rid) / "analyst-notes.md", report)
                report = render_report(receipt)
                videos = [t for k,t in all_tasks.items() if VIDEO.fullmatch(k) and t["status"]=="done"]
                confirmed = sum((t.get("receipt") or {}).get("timestamp_check")=="caption time matched" for t in videos)
                report += f"\n## Video evidence\n\n{len(videos)} timestamped links. {confirmed} timestamps matched local caption exports. The remainder are reviewer supplied. A timestamp does not prove interpretation.\n"
                if receipt and receipt["selection"]["selected"]:
                    for title, step in (("Design hypothesis", "proposal"), ("Proposed test", "evaluation")):
                        if all_tasks[step].get("note"):
                            report += "\n## " + title + " (reviewer supplied)\n\n" + all_tasks[step]["note"] + "\n"
            if report:
                atomic_write(run_folder(data, rid) / "report.md", report)
                run["report"] = True
            run["finished"] = stamp
        event(run, key, status, note or t["title"], worker)
        unresolved = (deterministic and key == "subject" and status == "done"
                      and t.get("receipt") and not t["receipt"]["selection"]["selected"])
        if require_subject and key == "subject" and status == "done" and (unresolved or note in {"incomplete", "unverified"}):
            run["decision"] = "hold"
            reason = t["receipt"]["summary"] if unresolved else "No subject comparison available. Research only for this run."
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
        # Platform reviews run in parallel. Some older studies also checked Roblox charts.
        platforms = max(eta.get("trend." + p, 0) for p in salience.PLATFORMS)
        serial = sum(eta.get("trend."+name, 0) for name in ("scan", "search", "activity", "topics", "formats"))
        return max(eta.get("trend.roblox", 0), serial + platforms)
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


def withdrawal(data, rid):
    """A corrected public report can withdraw a recommendation without editing a closed run."""
    run_folder(data, rid)  # Validate the ID before constructing the separate path.
    path = data / "withdrawals" / (rid + ".md")
    if path.is_file() and path.resolve() == data.resolve() / "withdrawals" / path.name:
        return path
    return None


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
        # Keep detailed validation inputs local. Only derived receipts go to the dashboard.
        r.pop("validation_input", None)
        if tasks(r).get("principles",{}).get("receipt"):
            tasks(r)["principles"].pop("receipt")
        if r.get("roblox_lock"):
            r["roblox_lock"].pop("candidates", None)
        if r.get("finished") and withdrawal(data, r["id"]):
            # Presentation only. Leave the original state, event history and source receipts intact.
            r.update(decision="hold", withdrawn=True, report=True)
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
