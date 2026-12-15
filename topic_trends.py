"""Read topic context or look for a specific video format in Roblox clips.

Offline plan by default. --input reads a Virlo response, a list of date-range
responses, or (with --check-format or --check) platform-keyed search responses.
Only --live spends credits. Only budget reservations are written to disk.

https://dev.virlo.ai/docs/topic-trends
https://dev.virlo.ai/docs/search
"""
import argparse
from datetime import date, datetime, timedelta, timezone
import http.client
import json
import re
import virlo_access
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import social


ZONES = {"global": "America/New_York", "us": "America/New_York", "ca": "America/Toronto",
         "gb": "Europe/London", "fr": "Europe/Paris", "br": "America/Sao_Paulo",
         "au": "Australia/Sydney", "sg": "Asia/Singapore"}


def lists(region, now, today):
    """Return daily list dates and queries. Virlo starts each list at 07:00 local."""
    local = now.astimezone(ZoneInfo(ZONES[region]))
    latest = local.date() - timedelta(days=int(local.hour < 7))
    dates = [latest - timedelta(days=i) for i in range(1 if today else 7)]
    base = dict(region=region, limit=100, top_exemplars=20)
    paths = []
    if today:
        paths.append("/v1/topic-trends/today?" + urlencode(base))
    else:
        # At ~15–20 topics per daily list, seven days can exceed the API's
        # 100-topic response limit. Preserve every category, split 4 + 3.
        offset = timedelta(days=int(region in ("au", "sg")))
        for group in (dates[:4], dates[4:]):
            params = dict(base, start_date=str(group[-1] - offset),
                          end_date=str(group[0] + timedelta(days=1) - offset))
            paths.append("/v1/topic-trends?" + urlencode(params))
    return [str(d) for d in dates], paths


def fetch(key, path):
    connection = http.client.HTTPSConnection("api.virlo.ai", timeout=25)
    try:
        connection.request("GET", path, headers={"Authorization": "Bearer " + key})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Request failed")
        return json.loads(response.read())
    finally:
        connection.close()


def topic(item, group, dates, now):
    subject = item["trend"]
    momentum = item.get("momentum") or {}
    flags, seen = [], set()
    if not subject.get("name"):
        raise ValueError("Missing subject")
    if group["local_date"] != dates[0]:
        flags.append("historical_reading")
    if item.get("trend_group_id") and item["trend_group_id"] != group["id"]:
        flags.append("earlier_list_filler")
    updated = social.parsed_time(momentum.get("updated_at"))
    detected = social.parsed_time(item.get("detected_at"))
    if not momentum or momentum.get("views_per_hour") is None:
        flags.append("unmeasured_momentum")
    if not updated or not detected or updated - detected < timedelta(hours=6):
        flags.append("provisional_momentum")
    if not updated or not timedelta(0) <= now - updated <= timedelta(hours=4):
        flags.append("stale_or_unknown_check")
    examples = [social.video(v, v.get("platform"), now, seen)
                for v in item.get("top_exemplars") or []]
    if not examples:
        flags.append("no_examples")
    return dict(id=subject.get("id"), name=subject["name"], description=subject.get("description"),
                category=subject.get("category"), local_date=group["local_date"],
                detected_at=item.get("detected_at"), updated_at=momentum.get("updated_at"),
                status=momentum.get("status"), views_per_hour=momentum.get("views_per_hour"),
                flags=flags, examples=examples)


def digest(docs, region, dates, now, *, today=False):
    topics, seen, flags, returned = [], set(), set(), set()
    for doc in docs:
        if not isinstance(doc["data"], list):
            raise ValueError("Expected daily lists")
        count = 0
        for group in doc["data"]:
            if group["region"] != region or not isinstance(group["trends"], list):
                raise ValueError("Check region and list type")
            local_day = date.fromisoformat(group["local_date"])
            day = local_day.isoformat()
            count += len(group["trends"])
            if day not in dates:
                flags.add("outside_requested_dates")
                # /today can fall back during the 07:00 refresh. Keep that
                # list as historical context without crediting today's date.
                if not today or (date.fromisoformat(dates[0]) - local_day).days not in (1, 2):
                    continue
                flags.add("older_daily_list")
            returned.add(day)
            for item in group["trends"]:
                row = topic(item, group, dates, now)
                identity = (day, row["id"] or row["name"])
                if identity in seen:
                    flags.add("duplicate_removed")
                    continue
                seen.add(identity)
                topics.append(row)
        if count >= 100:
            flags.add("possible_truncation")
    if not topics:
        flags.add("no_topics")
    missing = sorted(set(dates) - returned)
    if missing:
        flags.add("missing_daily_lists")
    return dict(topics=topics, missing_local_dates=missing, flags=sorted(flags),
                note="Daily readings can repeat a subject. Growth describes example videos. "
                     "Verify dates, paid status, distinct creators and Roblox relevance separately.")


def filter_status(body, data):
    """Check Virlo's plain-language filter receipt, not the clips' actual content."""
    applied, rejected = data.get("applied"), data.get("not_applied")
    if not all(isinstance(group, list) and all(isinstance(s, str) for s in group)
               for group in (applied, rejected)):
        return "unverifiable"
    labels = [" ".join(label.casefold().split()) for label in applied]
    if rejected or any("widened" in label for label in labels):
        return "widened"
    if body["platforms"][0] not in labels or "from " + body["posted_after"] not in labels:
        return "unverifiable"
    # "about: roblox + cue/alias" reports AND between ideas and OR within
    # one idea. A "prefer:" label alone is a ranking hint, not a filter.
    ideas = [idea.strip() for label in labels if label.startswith("about:")
             for idea in label.removeprefix("about:").split("+")]
    expected = {" ".join(cue.casefold().split()) for cue in body["topics"][1].split("|")}
    if len(ideas) == 2 and "roblox" in ideas:
        ideas.remove("roblox")
        if {cue.strip() for cue in re.split(r"[/|]", ideas[0])} == expected:
            return "exact"
    return "unverifiable"


def check(platform, now, doc, format_query=None):
    result = social.search(platform, now, 1, None, doc)
    if format_query:
        result["filter_status"] = filter_status(format_query, doc["data"])
        if result["filter_status"] != "exact":
            result["flags"].append("format_filter_not_confirmed")
    for clip, raw in zip(result["videos"], doc["data"]["videos"]):
        clip["primary_topic"] = (raw.get("intelligence") or {}).get("primary_topic")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Spend authorized Virlo credits")
    mode.add_argument("--input", type=Path, help="Offline API response(s)")
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--today", action="store_true", help="Latest regional list only")
    task.add_argument("--check-format", type=str.strip, metavar="CUE",
                      help="Check Roblox AND one format. Quote alternate phrases as 'cue|alias'.")
    task.add_argument("--check", type=str.strip, help="Check Roblox AND a named subject across three platforms")
    parser.add_argument("--region", choices=ZONES, default="global", help="Regional topic list")
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    result = dict(mode="live" if args.live else "export" if args.input else "plan",
                  as_of=now.isoformat(), status="discovery_only")
    searching = args.check_format is not None or args.check is not None
    if searching:
        term = args.check
        if args.check_format is not None:
            cues = [cue.strip() for cue in args.check_format.split("|")]
            if args.region != "global" or any(not cue or cue.casefold() == "roblox" for cue in cues):
                parser.error("--check-format needs a distinct format cue and uses the global library")
            term = "|".join(cues)
            result.update(format_cue=term, filter_note=(
                "Widened or unverifiable results are general leads only. An exact filter still "
                "requires manual checks of the format, organic Roblox use and creator baselines."))
        elif not args.check or args.region != "global":
            parser.error("--check needs a named subject and uses the global library")
        queries = {p: dict(social.query(p, now), topics=["Roblox", term]) for p in social.PATHS}
        result.update(queries=queries, live_estimate_usd=.15,
                      note="One page per platform. Check applied filters, age and actual relevance. "
                           "An offline response does not establish which query was sent.")
    else:
        dates, paths = lists(args.region, now, args.today)
        result.update(region=args.region, local_dates=dates, queries=paths,
                      live_estimate_usd=.25 * len(paths))
    key = virlo_access.credential() if args.live else ""
    if args.live and not key:
        print(json.dumps({"error": "Live access requires a Virlo key in Keychain or VIRLO_API_KEY."}))
        return 2
    if args.live:
        # Format and legacy subject searches share one weekly reservation.
        error = virlo_access.reserve(key, "subject" if searching else "topics",
                                     5 * len(queries) if searching else 25 * len(paths))
        if error:
            print(json.dumps({"error": error}))
            return 2
    if args.live or args.input:
        try:
            raw = json.loads(args.input.read_text(encoding="utf-8")) if args.input else None
            if searching:
                incomplete = False
                for platform, body in queries.items():
                    missing = {"filter_status": "unverifiable"} if args.check_format else {}
                    if incomplete and args.live:
                        result[platform] = dict(missing, flags=["not_requested_after_error"])
                        continue
                    try:
                        doc = social.request(key, body) if args.live else raw[platform]
                        result[platform] = check(platform, now, doc, body if args.check_format else None)
                    except social.ERRORS:
                        incomplete = True
                        result[platform] = dict(missing, flags=["missing_or_failed_response"])
                if incomplete:
                    result["status"] = "incomplete"
            else:
                docs = [fetch(key, path) for path in paths] if args.live else (
                    raw if isinstance(raw, list) else [raw])
                result.update(digest(docs, args.region, dates, now, today=args.today))
        except social.ERRORS:
            print(json.dumps({"error": "Response failed or invalid. No retries. Check coverage and billing."}))
            return 1
    output = json.dumps(result, ensure_ascii=False)
    if "virlo_tkn_" in output or (key and key in output):
        print(json.dumps({"error": "Suppressed possible credentials."}))
        return 2
    print(output)
    return 1 if result["status"] == "incomplete" else 0


if __name__ == "__main__":
    raise SystemExit(main())
