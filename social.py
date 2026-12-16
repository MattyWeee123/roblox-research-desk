"""Optional Virlo discovery. Offline unless --live is explicit. Only manual run reservations persist.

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

PATHS = {"tiktok": r"/@[\w.-]+/video/\d+", "instagram": r"/reels?/[\w-]+",
         "youtube": r"/shorts/[\w-]{11}"}
WEEK = timedelta(days=7)
CONTENT_PATH = "/v1/content-trends"
FORMAT_FIELDS = (
    "id", "name", "recipe", "constant_part", "swapped_part", "lifecycle",
    "lifecycle_since", "spotted_on", "first_seen_on", "last_seen_on",
    "creators_7d", "creators_prev_7d", "platforms", "videos_verified",
    "is_sound_meme", "sound_title", "made_with_ai_tool", "tool_name",
    "brand_safety", "effort",
)


def request(key, body=None):
    # The two fixed endpoints only serve research data. HTTPSConnection does
    # not follow redirects. Do not include the response body in errors.
    conn = http.client.HTTPSConnection("api.virlo.ai", timeout=25)
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}
    try:
        if body is None:
            conn.request("GET", CONTENT_PATH, headers=headers)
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
    if not isinstance(creator, str) or not creator.strip().lstrip("@"):
        flags.append("unknown_creator")
        creator = None
    if type(v.get("views")) is not int or v["views"] < 0:
        flags.append("unknown_views")
    info = v.get("intelligence") or {}
    return dict(platform=platform, url=url, creator=creator, publish_date=v.get("publish_date"),
                views=v.get("views"), likes=v.get("likes"), comments=v.get("comments"),
                shares=v.get("shares"), duration=v.get("duration"),
                hook=info.get("hook_type"), format=info.get("content_format"),
                is_paid=v.get("is_paid"), verified_fit=v.get("verified_fit"), flags=flags)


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


def format_examples(examples, now, seen, issues):
    clips, creators = [], set()
    if not isinstance(examples, list):
        return clips
    for raw in examples:
        try:
            clip = video(raw, raw.get("platform"), now, seen, example=True)
        except (ValueError, AttributeError, TypeError):
            issues.add("invalid_example")
            continue
        platform, username = clip["platform"], clip["creator"]
        if username:
            handle = username.strip().lstrip("@")
            identity = (platform, handle.casefold())
            if identity in creators:
                clip["flags"].append("repeated_creator")
            creators.add(identity)
            if clip["url"] and re.fullmatch(r"[\w.-]+", handle) and handle not in (".", ".."):
                if platform == "instagram":
                    clip["creator_url"] = f"https://www.instagram.com/{handle}/"
                elif platform == "tiktok":
                    clip["creator_url"] = clip["url"].split("/video/")[0]
                    if clip["creator_url"].split("@")[-1].casefold() != identity[1]:
                        clip["flags"].append("creator_mismatch")
                elif username.startswith("@"):
                    clip["creator_url"] = f"https://www.youtube.com/@{handle}"
        clips.append(clip)
    return clips


def formats(doc, now):
    """Keep the provider's order. A recipe match alone does not establish lift."""
    if not isinstance(doc["data"], list):
        raise ValueError("Expected a Content Trends list")
    flags, trends, seen, ids = set(), [], set(), set()
    updated = (doc.get("meta") or {}).get("updated_at")
    stamp = parsed_time(updated)
    if not stamp or stamp > now:
        flags.add("invalid_or_unknown_refresh")
    pagination = doc.get("pagination") or {}
    if (pagination.get("has_next_page") is not False or pagination.get("has_prev_page")
            or pagination.get("total", len(doc["data"])) != len(doc["data"])):
        flags.add("pagination_incomplete_or_unknown")
    growing = []
    for item in doc["data"]:
        if not isinstance(item, dict) or type(item.get("id")) is not int:
            flags.add("incomplete_format")
            continue
        if item["id"] in ids:
            flags.add("duplicate_format_removed")
            continue
        ids.add(item["id"])
        row = {k: item.get(k) for k in FORMAT_FIELDS}
        issues = set()
        counts_ok = all(type(row[k]) is int and row[k] >= 0
                        for k in ("creators_7d", "creators_prev_7d"))
        if (not all(isinstance(row[k], str) and row[k].strip() for k in ("name", "recipe"))
                or row["lifecycle"] not in ("new", "rising", "peaking", "fading", "archived")
                or not counts_ok):
            issues.add("incomplete_metadata")
        row["creator_change"] = (row["creators_7d"] - row["creators_prev_7d"]
                                 if counts_ok and "invalid_or_unknown_refresh" not in flags else None)
        row["examples"] = format_examples(item.get("examples"), now, seen, issues)
        if not row["examples"]:
            issues.add("no_examples")
        if issues:
            flags.add("incomplete_format")
        if (not issues and row["lifecycle"] in ("new", "rising", "peaking")
                and (row["creator_change"] or 0) > 0):
            growing.append(row["id"])
        row["flags"] = sorted(issues)
        trends.append(row)
    if not trends:
        flags.add("no_results")
    return dict(scope="global", updated_at=updated, age_seconds=(now-stamp).total_seconds() if stamp else None,
                total=pagination.get("total"), growing_ids=growing,
                flags=sorted(flags), trends=trends,
                warning="Discovery may lag about four days. The last seven daily counts are partial. "
                        "Compare creators_7d with creators_prev_7d. Verify Roblox adoption separately.")


ERRORS = (ValueError, OSError, http.client.HTTPException, TypeError, KeyError, AttributeError)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Spend Virlo credits using the configured key")
    parser.add_argument("--run-id", help="Reuse a manual run ID to guard against duplicate live requests")
    mode.add_argument("--input", type=Path, help="Offline provider response or bundle keyed by platform")
    parser.add_argument("--platform", choices=PATHS)
    parser.add_argument("--pages", type=int, default=1, help="Live pages per platform, 1 to 40")
    parser.add_argument("--formats", action="store_true", help="Include one format list with video searches")
    parser.add_argument("--formats-only", action="store_true",
                        help="One Content Trends list, no video searches (25 credits if live)")
    args = parser.parse_args(argv)
    if args.formats_only and (args.formats or args.platform or args.pages != 1):
        print(json.dumps({"error": "Use --formats-only without --formats, --platform or extra pages."}))
        return 2
    if not 1 <= args.pages <= 40:
        print(json.dumps({"error": "Use 1 to 40 pages per platform."}))
        return 2
    now = datetime.now(timezone.utc)
    platforms = [args.platform] if args.platform else list(PATHS)
    if args.formats_only:
        platforms = []
    include_formats = args.formats_only or args.formats
    credits = 5 * args.pages * len(platforms) + 25 * include_formats
    mode = "live" if args.live else "fixture" if args.input else "plan"
    result = dict(mode=mode, as_of=now.isoformat(), start=(now - WEEK).isoformat(),
                  queries={p: query(p, now) for p in platforms},
                  pages_per_platform=args.pages if platforms else 0,
                  global_formats=include_formats, live_estimate_usd=credits / 100,
                  warning="Discovery only. Check topic, format, sponsorship, reposts and creator "
                          "baselines independently. Views cannot establish viewer age or game earnings.")
    if include_formats:
        result["format_query"] = {"method": "GET", "path": CONTENT_PATH, "pages": 1}
    if mode == "plan":
        print(json.dumps(result))
        return 0

    key = virlo_access.credential() if args.live else ""
    if args.live and not key:
        print(json.dumps({"error": "Live access requires a Virlo key in Keychain or VIRLO_API_KEY."}))
        return 2
    if args.live:
        stage = "formats" if args.formats_only else "bundle" if args.formats else "social"
        error = virlo_access.reserve(key, stage, credits, run_id=args.run_id)
        if error:
            print(json.dumps({"error": error}))
            return 2
    bundle = {}
    if args.input:
        try:
            bundle = json.loads(args.input.read_text(encoding="utf-8"))
            if "data" in bundle:
                data = bundle["data"]
                name = ("formats" if args.formats_only or isinstance(data, list) else args.platform or
                        (data["videos"] or [{}])[0].get("platform"))
                bundle = {name: bundle}
            if not isinstance(bundle, dict):
                raise ValueError()
        except ERRORS:
            print(json.dumps({"error": "Cannot read provider JSON."}))
            return 2
    failed = False
    for name in platforms + (["formats"] if include_formats else []):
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
    if "virlo_tkn_" in output.lower() or (key and key in output):
        print(json.dumps({"error": "Refusing to print a possible key."}))
        return 2
    print(output)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
