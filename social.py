"""Optional Virlo discovery. Offline unless --live is explicit. Only budget reservations persist.

Provider schemas and prices: https://dev.virlo.ai/docs/search
and https://dev.virlo.ai/docs/content-trends
"""
import argparse
from datetime import datetime, timedelta, timezone
import http.client
import json
import virlo_access
from pathlib import Path
import re
from urllib.parse import urlsplit

PATHS = {"tiktok": r"/@[^/]+/video/\d+", "instagram": r"/reels?/[\w-]+",
         "youtube": r"/shorts/[\w-]{11}"}
WEEK = timedelta(days=7)


def request(key, body=None):
    # The two fixed endpoints only serve research data. HTTPSConnection does
    # not follow redirects. Do not include the response body in errors.
    conn = http.client.HTTPSConnection("api.virlo.ai", timeout=25)
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    try:
        if body is None:
            conn.request("GET", "/v1/content-trends", headers=headers)
        else:
            conn.request("POST", "/v1/search/videos", json.dumps(body), headers)
        reply = conn.getresponse()
        if reply.status != 200:
            raise ValueError("HTTP error")
        return json.loads(reply.read())
    finally:
        conn.close()


def query(platform, now):
    return dict(scope="virlo_library", topics=["Roblox"], platforms=[platform],
                posted_after=(now - WEEK).date().isoformat(), sort="rising",
                content_types=["video"])


def parsed_time(stamp):
    try:
        value = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        return value if value.tzinfo else None
    except ValueError:
        return None


def video(v, platform, now, seen, example=False):
    """Keep review flags visible. Even a URL match cannot rule out cross-posts."""
    flags = []
    link = urlsplit(str(v.get("url") or ""))
    path = link.path.rstrip("/")
    if (platform not in PATHS or link.scheme != "https"
            or link.netloc not in (platform + ".com", "www." + platform + ".com")
            or not re.fullmatch(PATHS[platform], path) or v.get("platform") != platform):
        flags.append("unverified_short_url_or_platform")
        url = None
    else:
        url = f"https://www.{platform}.com{path}"
        ident = (platform, path.split("/")[-1])
        if ident in seen:
            flags.append("duplicate")
        seen.add(ident)

    stamp = parsed_time(v.get("publish_date"))
    if stamp is None:
        flags.append("unknown_exact_time")
    elif not now - WEEK <= stamp <= now:
        flags.append("outside_week")
    if v.get("is_paid") is True or v.get("paid_signals"):
        flags.append("paid_or_suspected")
    elif v.get("is_paid") is not False:
        flags.append("unknown_paid_status")
    if v.get("is_duet") or v.get("is_stitch") or v.get("is_repost"):
        flags.append("possible_repost_or_remix")
    if example and v.get("verified_fit") is not True:
        flags.append("unverified_format_fit")

    creator = (v.get("author") or {}).get("username")
    if not creator:
        flags.append("unknown_creator")
    if type(v.get("views")) is not int or v["views"] < 0:
        flags.append("unknown_views")
    info = v.get("intelligence") or {}
    return dict(platform=platform, url=url, creator=creator, publish_date=v.get("publish_date"),
                views=v.get("views"), likes=v.get("likes"), comments=v.get("comments"),
                shares=v.get("shares"), duration=v.get("duration"),
                hook=info.get("hook_type"), format=info.get("content_format"),
                verified_fit=v.get("verified_fit"), flags=flags)


def search(platform, now, pages, key, fixture):
    videos, seen, flags, missing, cursors = [], set(), set(), [], set()
    applied, total = [], None
    body = query(platform, now)
    for page in range(pages):
        doc = request(key, body) if key else fixture
        data = doc["data"]
        if not isinstance(data["videos"], list):
            raise ValueError("Expected videos array")
        if not page:
            applied, total = data.get("applied"), data.get("total")
        if data.get("thin"):
            flags.add("thin")
        if data.get("not_applied"):
            flags.add("widened_filters")
            missing.extend(data["not_applied"])
        if (not all(isinstance(data.get(k), list) for k in ("applied", "not_applied"))
                or not all(isinstance(data.get(k), bool) for k in ("thin", "has_more"))):
            flags.add("incomplete_metadata")
        for item in data["videos"]:
            videos.append(video(item, platform, now, seen))
        if not data.get("has_more"):
            break
        cursor = data.get("next_cursor")
        if not isinstance(cursor, str) or not cursor or cursor in cursors or not key or page + 1 == pages:
            flags.add("more_pages_available")
            break
        cursors.add(cursor)
        body = {"cursor": cursor}
    if not videos:
        flags.add("no_results")
    return dict(flags=sorted(flags), applied=applied, not_applied=missing,
                total_matches=total, pages_read=page + 1, videos=videos)


def formats(doc, now):
    flags, trends, seen = [], [], set()
    updated = (doc.get("meta") or {}).get("updated_at")
    stamp = parsed_time(updated)
    if not stamp or not timedelta(0) <= now - stamp <= timedelta(hours=2):
        flags.append("stale_or_unknown_refresh")
    if doc.get("pagination", {}).get("has_next_page") is not False:
        flags.append("pagination_incomplete_or_unknown")
    for item in doc["data"]:
        fields = ("id", "name", "recipe", "lifecycle", "creators_7d", "creators_prev_7d")
        row = {k: item.get(k) for k in fields}
        row["examples"] = [video(v, v.get("platform"), now, seen, example=True)
                           for v in item.get("examples", [])]
        if (not row["examples"] or any(row[k] is None for k in fields)
                or any(type(row[k]) is not int or row[k] < 0 for k in fields[-2:])):
            flags.append("incomplete_format")
        trends.append(row)
    if not trends:
        flags.append("no_results")
    return dict(scope="global", updated_at=updated, flags=sorted(set(flags)), trends=trends,
                warning="Discovery may lag about four days. Recent daily counts are partial.")


ERRORS = (ValueError, OSError, http.client.HTTPException, TypeError, KeyError, AttributeError)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Spend Virlo credits using the configured key")
    mode.add_argument("--input", type=Path, help="Offline provider response or bundle keyed by platform")
    parser.add_argument("--platform", choices=PATHS)
    parser.add_argument("--pages", type=int, default=1, help="Live pages per platform, 1 to 40")
    parser.add_argument("--formats", action="store_true", help="Include one global format list")
    args = parser.parse_args(argv)
    if not 1 <= args.pages <= 40:
        print(json.dumps({"error": "Use 1 to 40 pages per platform."}))
        return 2
    now = datetime.now(timezone.utc)
    platforms = [args.platform] if args.platform else list(PATHS)
    mode = "live" if args.live else "fixture" if args.input else "plan"
    result = dict(mode=mode, as_of=now.isoformat(), start=(now - WEEK).isoformat(),
                  queries={p: query(p, now) for p in platforms}, pages_per_platform=args.pages,
                  global_formats=args.formats,
                  live_estimate_usd=(5 * args.pages * len(platforms) + 25 * args.formats) / 100,
                  warning="Discovery only. Check topic, format, sponsorship, reposts and creator "
                          "baselines independently. Views cannot establish viewer age or game earnings.")
    if mode == "plan":
        print(json.dumps(result))
        return 0

    key = virlo_access.credential() if args.live else ""
    if args.live and not key:
        print(json.dumps({"error": "Live access requires a Virlo key in Keychain or VIRLO_API_KEY."}))
        return 2
    if args.live:
        error = virlo_access.reserve(key, "social", 5 * args.pages * len(platforms) + 25 * args.formats)
        if error:
            print(json.dumps({"error": error}))
            return 2
    bundle = {}
    if args.input:
        try:
            bundle = json.loads(args.input.read_text(encoding="utf-8"))
            if "data" in bundle:
                data = bundle["data"]
                name = ("formats" if isinstance(data, list) else args.platform or
                        (data["videos"] or [{}])[0].get("platform"))
                bundle = {name: bundle}
            if not isinstance(bundle, dict):
                raise ValueError()
        except ERRORS:
            print(json.dumps({"error": "Cannot read provider JSON."}))
            return 2
    failed = False
    for name in platforms + (["formats"] if args.formats else []):
        if failed and args.live:
            result[name] = {"flags": ["not_requested_after_error"]}
            continue
        try:
            if name == "formats":
                result[name] = formats(request(key) if key else bundle[name], now)
            else:
                result[name] = search(name, now, args.pages, key, bundle.get(name))
        except ERRORS:
            result[name] = {"flags": ["missing_or_failed_response"]}
            failed = True
    output = json.dumps(result)
    if key and key in output:
        print(json.dumps({"error": "Refusing to print a possible key."}))
        return 2
    print(output)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
