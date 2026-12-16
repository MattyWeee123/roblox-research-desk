"""Discover trending subjects or check a named subject or format in Roblox posts.

Offline plan by default. --input reads a Virlo response, a list of date-range
responses, or (with --check-format or --check) platform-keyed search responses.
Only --live spends credits. Only manual run reservations are written to disk.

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
from urllib.parse import urlencode, urlsplit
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
    if not updated or not detected or detected > updated:
        flags.append("unknown_or_invalid_interval")
    if not updated or updated > now:
        flags.append("unknown_or_future_check")
    examples = [social.video(v, v.get("platform"), now, seen)
                for v in item.get("top_exemplars") or []]
    if not examples:
        flags.append("no_examples")
    return dict(id=subject.get("id"), name=subject["name"], description=subject.get("description"),
                category=subject.get("category"), local_date=group["local_date"],
                detected_at=item.get("detected_at"), updated_at=momentum.get("updated_at"),
                age_seconds=(now-updated).total_seconds() if updated else None,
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


def slideshow_leads(platform, now, data):
    """Return photo leads separately. Video filters and growth scores don't cover them."""
    section = data.get("slideshows")
    out = dict(status="discovery_only", items=[], flags=[])
    if section is None:
        out["flags"].append("slideshow_unavailable" if "slideshows" in data else "missing_slideshow_data")
        return out
    if not isinstance(section, dict) or not isinstance(section.get("items"), list):
        raise ValueError("Expected slideshow items")
    total, rejected = section.get("total"), section.get("not_applied")
    out["sort_used"] = section.get("sort_used")
    if out["sort_used"] != "rising":
        out["flags"].append("no_rising_sort")
    if isinstance(rejected, list) and all(isinstance(s, str) for s in rejected):
        out["not_applied"] = rejected
        if rejected:
            out["flags"].append("unapplied_filters")
    else:
        out["flags"].append("missing_filter_receipt")
    if type(total) is int and total >= len(section["items"]):
        out["total"] = total
        if total > len(section["items"]):
            out["flags"].append("more_results_available")
    else:
        out["flags"].append("unknown_total")
    if not section["items"]:
        out["flags"].append("no_results")
    pattern = {"tiktok": r"/@([\w.-]+)/photo/(\d+)", "instagram": r"/p/([\w-]+)"}[platform]
    seen = set()
    for item in section["items"]:
        link = urlsplit(str(item.get("url") or ""))
        path = link.path.rstrip("/")
        match = re.fullmatch(pattern, path)
        if (link.scheme != "https" or link.netloc not in (platform + ".com", "www." + platform + ".com")
                or not match or item.get("platform") != platform):
            out["flags"].append("unverified_slideshow_url_or_platform")
            continue
        ident = path.rsplit("/", 1)[-1]
        if ident in seen:
            out["flags"].append("duplicate_removed")
            continue
        seen.add(ident)
        flags = []
        stamp = social.parsed_time(item.get("publish_date"))
        if stamp is None:
            flags.append("unknown_exact_time")
        elif not now - social.WEEK <= stamp <= now:
            flags.append("outside_week")
        creator = (item.get("author") or {}).get("username")
        if not isinstance(creator, str) or not creator.strip().lstrip("@"):
            flags.append("unknown_creator")
            creator = None
        elif platform == "tiktok" and creator.strip().lstrip("@").casefold() != match[1].casefold():
            flags.append("creator_mismatch")
        if item.get("is_paid") is True or item.get("paid_signals") or item.get("is_eligible_for_commission"):
            flags.append("paid_or_suspected")
        elif item.get("is_paid") is not False:
            flags.append("unknown_paid_status")
        out["items"].append(dict(url=f"https://www.{platform}.com{path}", creator=creator,
                                 publish_date=item.get("publish_date"), region=item.get("region"),
                                 views=item.get("views"), is_paid=item.get("is_paid"), flags=flags))
    return out


def check(platform, now, doc, query=None, *, subject=False):
    result = social.search(platform, now, 1, None, doc)
    if query:
        result["filter_status"] = filter_status(query, doc["data"])
        if result["filter_status"] != "exact":
            result["flags"].append("subject_filter_not_confirmed" if subject else "format_filter_not_confirmed")
        if "slideshow" in query.get("content_types", []):
            result["slideshows"] = slideshow_leads(platform, now, doc["data"])
            if not result["videos"] and result["slideshows"]["items"]:
                result["flags"].remove("no_results")
                result["flags"].append("no_video_results")
    for clip, raw in zip(result["videos"], doc["data"]["videos"]):
        clip["primary_topic"] = (raw.get("intelligence") or {}).get("primary_topic")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Spend authorized Virlo credits")
    parser.add_argument("--run-id", help="Reuse a manual run ID to guard against duplicate live requests")
    mode.add_argument("--input", type=Path, help="Offline API response(s)")
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--today", action="store_true", help="Latest regional list only")
    task.add_argument("--check-format", type=str.strip, metavar="CUE",
                      help="Check Roblox AND one format. Quote alternate phrases as 'cue|alias'.")
    task.add_argument("--check", type=str.strip, metavar="SUBJECT",
                      help="Check Roblox AND one subject. Quote alternate phrases as 'subject|alias'.")
    parser.add_argument("--prefer-format", type=str.strip, metavar="CUE",
                        help="With --check, prefer a visual format without requiring it.")
    parser.add_argument("--region", choices=ZONES, default="global", help="Regional topic list")
    args = parser.parse_args(argv)
    if args.prefer_format is not None and (args.check is None or not args.prefer_format
            or len(args.prefer_format) > 300 or re.search(r"\bonly\b", args.prefer_format, re.I)):
        parser.error("--prefer-format needs --check and a visual cue of 1–300 characters without 'only'")
    now = datetime.now(timezone.utc)
    result = dict(mode="live" if args.live else "export" if args.input else "plan",
                  as_of=now.isoformat(), status="discovery_only")
    searching = args.check_format is not None or args.check is not None
    if searching:
        value = args.check if args.check is not None else args.check_format
        cues = [cue.strip() for cue in value.split("|")]
        if args.region != "global" or any(not cue or cue.casefold() == "roblox" for cue in cues):
            parser.error("Use a distinct subject or format cue and the global library")
        term = "|".join(cues)
        queries = {p: dict(social.query(p, now), topics=["Roblox", term]) for p in social.PATHS}
        if args.check_format is not None:
            result.update(format_cue=term, filter_note=(
                "Widened or unverifiable results are general leads only. An exact filter still "
                "requires manual checks of the format, organic Roblox use and creator baselines."))
        else:
            result.update(subject=term, filter_note=(
                "Filter status applies to video subject searches only. A format preference does "
                "not establish a match. Review slideshow leads separately. They lack rising scores."))
            for platform, body in queries.items():
                if platform in ("tiktok", "instagram"):
                    body["content_types"].append("slideshow")
                if args.prefer_format:
                    body["looks_like"] = args.prefer_format
        result.update(queries=queries, live_estimate_usd=.15,
                      note="One page per platform. Check applied filters, age and actual relevance. "
                           "An offline response does not establish which query was sent.")
    else:
        dates, paths = lists(args.region, now, args.today)
        result.update(region=args.region, local_dates=dates, queries=paths,
                      live_estimate_usd=.25 * len(paths))
    key = virlo_access.credential() if args.live else ""
    if any("virlo_tkn_" in cue.lower() or (key and key in cue)
           for cue in (args.check or "", args.check_format or "", args.prefer_format or "")):
        print(json.dumps({"error": "Suppressed possible credentials."}))
        return 2
    if args.live and not key:
        print(json.dumps({"error": "Live access requires a Virlo key in Keychain or VIRLO_API_KEY."}))
        return 2
    if args.live:
        # Subject and format checks share a stage when a run ID is supplied.
        error = virlo_access.reserve(key, "subject" if searching else "topics",
                                     5 * len(queries) if searching else 25 * len(paths),
                                     run_id=args.run_id)
        if error:
            print(json.dumps({"error": error}))
            return 2
    if args.live or args.input:
        try:
            raw = json.loads(args.input.read_text(encoding="utf-8")) if args.input else None
            if searching:
                incomplete = False
                for platform, body in queries.items():
                    missing = {"filter_status": "unverifiable"}
                    if incomplete and args.live:
                        result[platform] = dict(missing, flags=["not_requested_after_error"])
                        continue
                    try:
                        doc = social.request(key, body) if args.live else raw[platform]
                        result[platform] = check(platform, now, doc, body, subject=args.check is not None)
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
    if "virlo_tkn_" in output.lower() or (key and key in output):
        print(json.dumps({"error": "Suppressed possible credentials."}))
        return 2
    print(output)
    return 1 if result["status"] == "incomplete" else 0


if __name__ == "__main__":
    raise SystemExit(main())
