"""On-demand cultural discovery. A preview never makes a request.

Roblox supplies leads. Check them on TikTok, Instagram Reels and YouTube Shorts. Preserve unknowns.
Provider docs: https://dev.virlo.ai/docs/{hashtags,search,raw,credits}
"""
import argparse
from datetime import datetime, timedelta, timezone
import http.client
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode

import social
import shortlists
import tracker
import virlo_access

PLATFORMS = shortlists.PLATFORMS
# Two platform hashtag charts and one search page per platform, 5 credits each.
DISCOVERY_CREDITS = 3 * 5 * len(PLATFORMS)
ROOT = Path(__file__).resolve().parent / ".desk"
ERRORS = (OverflowError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException, OSError)


def discovery(now):
    """UTC date windows are inclusive. Search pages are a separate rolling sample."""
    day = now.astimezone(timezone.utc).date()
    for platform in PLATFORMS:
        for label, offset in (("recent", 1), ("prior", 8)):
            end = day - timedelta(days=offset)
            query = urlencode(dict(start_date=str(end - timedelta(days=6)), end_date=str(end),
                                   limit=100, order_by="count"))
            yield platform, label, f"/v1/{platform}/hashtags?{query}", None
        body = dict(scope="virlo_library", platforms=[platform],
                    posted_after=str(day - timedelta(days=7)), sort="rising", content_types=["video"])
        yield platform, "videos", "/v1/search/videos", body


def request(key, path, body=None):
    if body is not None:
        return social.request(key, body)
    conn = http.client.HTTPSConnection("api.virlo.ai", timeout=45)
    try:
        conn.request("GET", path, headers={"Authorization": "Bearer " + key})
        reply = conn.getresponse()
        if reply.status != 200:
            raise ValueError("Virlo HTTP " + str(reply.status))
        return json.loads(reply.read(8_000_000))
    finally:
        conn.close()


def tags(rows):
    if not isinstance(rows, list):
        raise ValueError("Expected hashtag rows")
    out = {}
    for rank, row in enumerate(rows, 1):
        name = str(row["hashtag"]).strip().lstrip("#").casefold()
        n, views = row["count"], row.get("total_views")
        if not name or type(n) is not int or n < 0 or name in out:
            raise ValueError("Invalid or duplicate chart row")
        out[name] = dict(rank=rank, posts=n, views=views if type(views) is int and views >= 0 else None)
    return out


def compare(recent, prior):
    # A missing top-100 entry is censored, not zero. Never combine platform views.
    result = []
    for name, row in recent.items():
        previous = prior.get(name, {}).get("posts")
        change = round(100 * (row["posts"] / previous - 1), 2) if previous else None
        result.append(dict(tag=name, **row, prior=previous, post_growth_pct=change))
    return result


def page(data, platform, now):
    if platform not in PLATFORMS or not isinstance(data["videos"], list):
        raise ValueError("Expected TikTok videos, Instagram Reels or YouTube Shorts.")
    seen, videos = set(), []
    for row in data["videos"]:
        video = social.video(row, platform, now, seen)
        if not video["url"] or "duplicate" in video["flags"]:
            continue
        info = row.get("intelligence") or {}
        video.update(subject=info.get("primary_topic"), description=str(row.get("description") or "")[:300],
                     hashtags=row.get("hashtags"), summary=str(info.get("summary") or "")[:320])
        videos.append(video)
    excluded = len(data["videos"]) - len(videos)
    return dict(videos=videos, excluded=excluded,
                applied=data.get("applied"), relaxed=data.get("not_applied"),
                more=data.get("has_more"), total=data.get("total"), thin=data.get("thin"),
                overview=None if excluded or data.get("not_applied") else data.get("overview"))


def visibility(platforms):
    """Count broad video rows only. A ranked page cannot estimate trend recall."""
    def counts(rows, total):
        pct = None
        if rows is not None and type(total) is int and total > 0 and rows <= total:
            pct = round(rows * 100 / total, 5)
        return dict(rows=rows, matches=total, page_pct=pct)

    pages = {}
    for platform in PLATFORMS:
        page_data = platforms.get(platform, {}).get("videos") or {}
        rows = page_data.get("videos")
        pages[platform] = counts(len(rows) if isinstance(rows, list) else None,
                                 page_data.get("total"))
    combined = None
    if all(row["rows"] is not None and type(row["matches"]) is int
           and row["matches"] >= row["rows"] for row in pages.values()):
        combined = counts(sum(row["rows"] for row in pages.values()),
                          sum(row["matches"] for row in pages.values()))
    return dict(by_platform=pages, combined=combined, trend_recall=None)


def scan(now, fetch):
    result = dict(as_of=now.isoformat(), platforms={}, errors=[], sources=[])
    for platform, part, url, body in discovery(now):
        dst = result["platforms"].setdefault(platform, {})
        result["sources"].append(dict(platform=platform, part=part, path=url, body=body))
        try:
            data = fetch(url, body)["data"]
            dst[part] = page(data, platform, now) if part == "videos" else tags(data)
        except ERRORS as exc:
            result["errors"].append(dict(platform=platform, part=part, error=type(exc).__name__))
    for dst in result["platforms"].values():
        dst["chart"] = compare(dst.get("recent", {}), dst.get("prior", {}))
        dst["prior_size"] = len(dst.get("prior", {}))
        dst["prior_only"] = sorted(set(dst.pop("prior", {})).difference(dst.pop("recent", {})))
    result["visibility"] = visibility(result["platforms"])
    return result


def links(now):
    """Offline starting links only. An operator must inspect the three feeds."""
    return dict(as_of=now.isoformat(), mode="manual_links", credits=0, posts_collected=0,
                links={"tiktok": "https://www.tiktok.com/explore",
                       "instagram": "https://www.instagram.com/reels/",
                       "youtube": "https://www.youtube.com/shorts/"},
                note="No posts fetched. Inspect TikTok videos, Instagram Reels and YouTube Shorts manually.")


def lookup(platform, action, term):
    if platform not in PLATFORMS or action not in ("search", "transcript", "detail", "comments", "creator_videos"):
        raise ValueError("Choose TikTok, Instagram or YouTube and search, transcript, detail, comments or creator_videos.")
    if not term.strip() or len(term) > 200 or "virlo_tkn_" in term.lower():
        raise ValueError("Use a public keyword or video ID.")
    if action == "creator_videos":
        handle = term.removeprefix("@")
        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,79}", handle):
            raise ValueError("Use a public creator handle.")
        return f"/v1/raw/{platform}/creator/{handle}/videos"
    if action == "search":
        return f"/v1/raw/{platform}/search?" + urlencode({"q":term})
    if action == "transcript" and platform == "instagram":
        raise ValueError("Reels transcripts are unavailable.")
    # On YouTube a transcript or comments response alone cannot establish short form.
    # Supply the ID from the verified /shorts/ link found in search.
    if platform == "youtube" and not re.fullmatch(r"[a-zA-Z0-9_-]{11}", term):
        raise ValueError("Use the 11-character video ID from a verified YouTube Short.")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,50}", term):
        raise ValueError("Use a public post ID.")
    path = "video" if action == "detail" else "video/" + action
    return f"/v1/raw/{platform}/{path}?" + urlencode({"id":term})


def lookup_result(platform, action, data, term=None):
    """Drop other platforms, photo posts and ambiguous links from named searches."""
    if platform not in PLATFORMS:
        raise ValueError("Unsupported discovery source.")
    if action == "transcript":
        if (platform == "instagram" or not isinstance(data, dict) or data.get("platform") != platform
                or not data.get("video_id") or (term is not None and data["video_id"] != term)):
            raise ValueError("Transcript does not match the requested TikTok video or YouTube Short.")
        return data
    if action == "comments":
        return data
    multiple = action in ("search", "creator_videos")
    rows = data if multiple else [data]
    if not isinstance(rows, list):
        raise ValueError("Expected video search results.")
    seen, eligible = set(), []
    now = datetime.now(timezone.utc)
    for row in rows:
        if action == "creator_videos":
            author = str((row.get("author") or {}).get("handle") or "").lstrip("@").casefold()
            if not author or author != (term or "").lstrip("@").casefold():
                continue
        video = social.video(row, platform, now, seen)
        if video["url"] and "duplicate" not in video["flags"]:
            eligible.append(row)
    if multiple:
        return eligible
    if not eligible or (term is not None and str(eligible[0].get("id")) != term):
        raise ValueError("Could not confirm the requested TikTok video, Instagram Reel or YouTube Short.")
    return eligible[0]


def save_search(run_id, step, platform, term, items):
    """Keep public source identity and dates. Discard private media links and account data."""
    from short_evidence import stamp
    records = []
    for row in items:
        link = row["url"].split("?",1)[0].split("#",1)[0]
        records.append({"url":link, "published":stamp(row.get("published_at"))})
    dest = tracker.run_folder(ROOT,run_id) / "validation" / f"{step}.json"
    tracker.atomic_write(dest,json.dumps(dict(term=term.strip().casefold(),platform=platform,items=records)))


def live_key(run_id, stage, amount):
    run = tracker.read(ROOT, run_id)
    if stage == "culture" and run["workflow"] == tracker.WORKFLOW:
        raise ValueError("Use the Roblox scan first, then a targeted --lookup. No broad Virlo batch.")
    allowed = ["trend." + x for x in PLATFORMS] + ["trend.topics", "trend.formats"]
    if (run.get("stages") and "trend.scan" in tracker.tasks(run) and any(tracker.tasks(run)[k]["status"]!="done"
            for k in ("trend.scan","trend.search"))):
        raise ValueError("Complete Roblox discovery and search before paid checks.")
    if (run["finished"] or run["date"] != tracker.local_day() or run["workflow"] != tracker.WORKFLOW
            or not any(tracker.tasks(run)[k]["status"] == "running" for k in allowed)):
        raise ValueError("Start the corresponding manual research step first.")
    tracker.verify_lock(ROOT, run)
    key = virlo_access.credential()
    if not key:
        raise ValueError("Virlo key unavailable.")
    error = virlo_access.reserve(key, stage, amount, run_id=run_id)
    if error:
        raise ValueError(error)
    return key


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--live", metavar="RUN", help="Run one targeted prepaid lookup after Roblox discovery")
    mode.add_argument("--links", action="store_true", help="Just print manual links, offline")
    mode.add_argument("--free", action="store_true", help="Read short-form charts and public previews, no paid calls")
    p.add_argument("--lookup", nargs=3, metavar=("PLATFORM","ACTION","QUERY_OR_ID"),
                   help="Search, creator_videos, detail or comments on all three feeds. TikTok and YouTube Shorts transcripts only.")
    p.add_argument("--step", type=int, help="Unique check number within this manual run")
    a = p.parse_args(argv)
    now = datetime.now(timezone.utc)
    if a.step is not None and not a.lookup:
        p.error("--step only applies to a single lookup.")
    if a.lookup:
        platform, action, term = a.lookup
        if a.free or a.links:
            p.error("Lookups require a Virlo preview or --live.")
        try:
            path = lookup(platform, action, term)
        except ValueError as exc:
            p.error(str(exc))
        if a.live:
            if not a.step or a.step < 1:
                p.error("Give a positive --step for this lookup.")
            key = live_key(a.live, "check" + str(a.step), 1)
            result = lookup_result(platform, action, request(key, path)["data"], term)
            if action == "search":
                save_search(a.live, a.step, platform, term, result)
        else:
            result = dict(path=path, credits=1)
    elif a.links:
        result = links(now)
    elif a.free:
        result = dict(as_of=now.isoformat(), mode="free", credits=0,
                      discovery=shortlists.supplement({}, now, ROOT))
    elif a.live:
        p.error("Choose a targeted --lookup and --step after roblox_trends.py. Broad paid scans are retired.")
    else:
        result = dict(credits=0, first="python3 roblox_trends.py RUN scan", credits_per_lookup=1,
                      platforms=PLATFORMS, actions=["search","detail","comments","transcript","creator_videos"],
                      note="No Instagram transcript endpoint. Pass --lookup to preview one request.")
    print(json.dumps(result, ensure_ascii=False))
    return 1 if (isinstance(result, dict) and
                 (result.get("errors") or (not a.lookup and result.get("discovery", {}).get("gaps")))) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ERRORS as err:
        sys.exit("Culture check failed. " + (str(err) if type(err) is ValueError else type(err).__name__))
