"""Build an auditable on-demand research queue. No model, browser login or private data."""
import argparse
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.parse
import uuid
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
DEV = ("all",)
DEVICE_KEYS = {"all": "all"}
CHART = {"E": "top-earning"}
CONTEXT = {"trending":"top-trending", "new":"up-and-coming", "popular":"most-popular",
           "social":"fun-with-friends", "revisited":"top-revisited"}
METHOD = "top-earning-worldwide-all-devices"
SIZE = 50
URL = "https://apis.roblox.com/explore-api/v1/get-sort-content"
LOCAL = ZoneInfo("America/New_York")


def download(device, sort):
    query = urllib.parse.urlencode(dict(country="all", device=device, sortId=sort,
                                       sessionId=str(uuid.uuid4())))
    try:
        content = subprocess.check_output([
            "curl", "--disable", "--fail", "--silent", "--show-error",
            "--max-time", "18", "--retry", "2", "--retry-max-time", "35",
            URL + "?" + query,
        ], stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"Could not fetch {device} {sort} (curl {exc.returncode}). "
                           "Check network access and retry the screen.") from exc
    data = json.loads(content)
    data["fetched"] = datetime.now(timezone.utc).isoformat()
    time.sleep(0.35)
    return data


@contextmanager
def _step(callback, task, note):
    callback(task, "running", note)
    try:
        yield
    except Exception as exc:
        callback(task, "failed", f"{type(exc).__name__}: {exc}")
        raise


def _parse_chart(data, device, sort):
    filters = {"country=all", "age=all", "device=" + device}
    if data["sortId"] != sort or set(data["appliedFilters"].split(",")) != filters:
        raise ValueError("Unexpected chart or filters for " + device + " " + sort)
    games = data["games"][:SIZE]
    if any(g.get("isSponsored") for g in games):
        raise ValueError("Promoted row in " + device + " " + sort)
    return {
        "fetched": data["fetched"],
        "definition": data["topicLayoutData"]["infoText"],
        "rows": [[g["universeId"], g["rootPlaceId"], g["name"].strip(), g["genreL1"]]
                 for g in games],
    }


def _validate_chart(key, chart):
    stamp = datetime.fromisoformat(chart["fetched"].replace("Z", "+00:00"))
    if stamp.tzinfo is None or not isinstance(chart["definition"], str) or not chart["definition"].strip():
        raise ValueError("Missing time zone or chart definition for " + key)
    rows = chart["rows"]
    if len(rows) != SIZE:
        raise ValueError(f"Expected {SIZE} rows for {key}")
    seen = set()
    for uid, place, name, genre in rows:
        if (type(uid) is not int or uid <= 0 or uid in seen or
                type(place) is not int or place <= 0 or
                not isinstance(name, str) or not name.strip() or
                not isinstance(genre, str) or not genre.strip()):
            raise ValueError("Invalid or duplicate row in " + key)
        seen.add(uid)
    return stamp


def _validate(snapshot, expected_day):
    charts = snapshot["charts"]
    if set(charts) != {d + "/" + col for d in DEV for col in CHART}:
        raise ValueError("Unexpected set of charts or devices")
    stamps = [_validate_chart(key, chart) for key, chart in charts.items()]
    if max(stamps) - min(stamps) > timedelta(hours=1):
        raise ValueError("Chart retrieval times differ by more than one hour")
    day = min(stamps).astimezone(LOCAL).date()
    if snapshot["date"] != str(day) or day != expected_day:
        raise ValueError("Unexpected observation date. Check the snapshot and retry.")


def _write_snapshot(path, snapshot):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with tmp:
            json.dump(snapshot, tmp, ensure_ascii=False, separators=(",", ":"))
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def shortlist(snapshot, previous=None):
    """Preserve the worldwide all-device Top Earning order verbatim."""
    source = snapshot["charts"]["all/E"]
    _validate_chart("all/E", source)
    last = {row[0]: n for n, row in enumerate(previous["charts"]["all/E"]["rows"], 1)} if previous else {}
    queue = []
    for rank, (uid, place, name, genre) in enumerate(source["rows"], 1):
        entry = dict(rank=rank, role=f"Top Earning #{rank}", game=name,
                     genre=genre, universe=uid, url=f"https://www.roblox.com/games/{place}")
        if previous:
            entry["prior_rank"] = last.get(uid)
        queue.append(entry)
    return dict(as_of_ET=snapshot["date"], prior=previous["date"] if previous else None,
                method=METHOD, unique=len(queue), rank_limit=SIZE, queue=queue,
                fetched=source["fetched"], definition=source["definition"])


def context(name):
    """Get a separate chart only when a follow-up question needs it."""
    slug = CONTEXT[name]
    chart = _parse_chart(download("all", slug), "all", slug)
    _validate_chart(slug, chart)
    return {"sort": slug, **chart}


def collect(history, callback, *, reuse=True):
    """Screen the current Eastern day. Emit callback(task_id, status, note).

    An invalid cached snapshot stops the screen. Pass reuse=False to refresh
    today's data. No snapshot is replaced until all checks and selection pass.
    """
    return _collect(Path(history), callback, reuse=reuse)


def _collect(history, callback, *, reuse=True, show=None, import_dir=None, save=True):
    day = show or datetime.now(LOCAL).date()
    path = history / f"{day}.json"
    cached = show or (reuse and not import_dir and path.exists())
    snapshot = {"charts": {}}
    if cached:
        try:
            snapshot = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            callback("validate", "running", "Checking the saved snapshot.")
            callback("validate", "failed", f"Unable to read {path.name}. Retry with fresh charts.")
            raise ValueError(f"Unreadable snapshot {path.name}") from exc

    stamps = []
    for device in DEV:
        for col, sort in CHART.items():
            task = f"chart.{DEVICE_KEYS[device]}.{col}"
            key = device + "/" + col
            verb = "Checking saved" if cached else "Importing" if import_dir else "Fetching"
            with _step(callback, task, f"{verb} {sort} for {device}."):
                if not cached:
                    if import_dir:
                        source = import_dir / f"{device}_all_{sort}.json"
                        data = json.loads(source.read_text(encoding="utf-8"))
                    else:
                        data = download(device, sort)
                    snapshot["charts"][key] = _parse_chart(data, device, sort)
                chart = snapshot["charts"][key]
                stamps.append(_validate_chart(key, chart))
            action = "Reused" if cached else "Imported" if import_dir else "Fetched"
            callback(task, "done", f"{action} {SIZE} ranks from {chart['fetched']}.")

    with _step(callback, "validate", "Checking coverage, dates and row integrity."):
        if not cached:
            snapshot["date"] = min(stamps).astimezone(LOCAL).date().isoformat()
        if import_dir:
            day = date.fromisoformat(snapshot["date"])
            path = history / f"{day}.json"
        _validate(snapshot, day)
    callback("validate", "done", f"Validated {len(stamps) * SIZE} chart positions.")

    with _step(callback, "compare", "Checking last week's chart definitions and ranks."):
        prior_day = day - timedelta(days=7)
        prior_path = history / f"{prior_day}.json"
        previous = None
        if prior_path.exists():
            previous = json.loads(prior_path.read_text(encoding="utf-8"))
            _validate(previous, prior_day)
            if any(v["definition"] != previous["charts"][k]["definition"]
                   for k, v in snapshot["charts"].items()):
                raise ValueError("Chart definitions changed. Review before comparing.")
    callback("compare", "done", f"Matched the {prior_day} snapshot." if previous else
             "Baseline only. No snapshot from seven days earlier.")

    with _step(callback, "shortlist", "Keeping all 50 games in the published Top Earning order."):
        result = shortlist(snapshot, previous)
        if save and not cached and not (import_dir and path.exists()):
            _write_snapshot(path, snapshot)
    callback("shortlist", "done", f"Ranked {len(result['queue'])} references from {result['unique']} games.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, default=BASE / ".desk" / METHOD)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--context", choices=list(CONTEXT), help="Read an optional chart separately")
    source.add_argument("--import-dir", type=Path)
    source.add_argument("--show", type=date.fromisoformat)
    source.add_argument("--check-live", action="store_true", help="Verify live data without saving")
    args = parser.parse_args()
    try:
        result = context(args.context) if args.context else _collect(args.history, lambda *_: None, reuse=not args.check_live,
                          show=args.show, import_dir=args.import_dir, save=not args.check_live)
    except (ValueError, TypeError, KeyError, RuntimeError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
