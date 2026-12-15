"""On-demand cultural discovery. A preview never makes a request.

The public feeds and platform charts are lead generators. Preserve unknowns.
Provider docs: https://dev.virlo.ai/docs/{hashtags,search,raw,credits}
"""
import argparse
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import http.client
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode, quote
from xml.etree import ElementTree

import public_feed
import social
import tracker
import virlo_access

PLATFORMS = ("tiktok", "instagram", "youtube")
ROOT = Path(__file__).resolve().parent / ".desk"
ERRORS = (ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException, OSError)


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
    seen, videos = set(), []
    for row in data["videos"]:
        video = social.video(row, platform, now, seen)
        info = row.get("intelligence") or {}
        video.update(subject=info.get("primary_topic"), description=str(row.get("description") or "")[:300],
                     hashtags=row.get("hashtags"), summary=str(info.get("summary") or "")[:320])
        videos.append(video)
    return dict(videos=videos, applied=data.get("applied"), relaxed=data.get("not_applied"),
                more=data.get("has_more"), total=data.get("total"), thin=data.get("thin"))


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
    return result


def searches(xml, now):
    result = []
    for item in ElementTree.fromstring(xml).findall("./channel/item"):
        stamp = parsedate_to_datetime(item.findtext("pubDate"))
        if not timedelta(0) <= now - stamp <= timedelta(days=7):
            continue
        result.append(dict(query=item.findtext("title"), date=stamp.isoformat(),
                           traffic=item.findtext("{*}approx_traffic")))
    return result


def free(now):
    result = dict(as_of=now.isoformat(), google={}, outliers=[], errors=[])
    for country in ("US", "GB", "CA", "AU"):
        conn = http.client.HTTPSConnection("trends.google.com", timeout=15)
        try:
            conn.request("GET", "/trending/rss?geo=" + country)
            res = conn.getresponse()
            if res.status != 200:
                raise ValueError()
            result["google"][country] = searches(res.read(2_000_000), now)
        except ERRORS + (ElementTree.ParseError,):
            result["errors"].append("Google Trends " + country)
        finally:
            conn.close()
    try:
        rows = public_feed.fetch()
        for row in rows:
            result["outliers"].append({k:row.get(k) for k in
                ("title", "platform", "handle", "postLink", "views", "contentType", "outlierScore")})
    except ERRORS:
        result["errors"].append("Viral Outliers")
    return result


def lookup(platform, action, term):
    if not term.strip() or len(term) > 200 or "virlo_tkn_" in term.lower():
        raise ValueError("Use a public keyword or video ID.")
    if action == "search":
        return f"/v1/raw/{platform}/search?" + urlencode({"q":term})
    if action == "transcript" and platform == "instagram":
        raise ValueError("Reels transcripts are unavailable.")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,50}", term):
        raise ValueError("Use a public post ID.")
    path = "video" if action == "detail" else "video/" + action
    return f"/v1/raw/{platform}/{path}?" + urlencode({"id":term})


def performance(tag, now, fetch=None):
    """Check a specific tag even if it was absent from the top 100."""
    tag = tag.lstrip("#").casefold()
    if not re.fullmatch(r"[\w]{1,100}", tag) or "virlo_tkn_" in tag:
        raise ValueError("Use one hashtag.")
    result = dict(tag=tag, scope="Virlo combined tag data, not a subject or unique audience",
                  credits=10, queries=[], errors=[])
    for label, days in (("recent", 1), ("prior", 8)):
        end = now.astimezone(timezone.utc).date() - timedelta(days=days)
        query = urlencode(dict(start_date=str(end - timedelta(days=6)), end_date=str(end)))
        url = f"/v1/hashtags/{quote(tag)}/performance?{query}"
        result["queries"].append(url)
        if fetch:
            try:
                row = fetch(url)["data"]
                if (str(row["hashtag"]).casefold().lstrip("#") != tag
                        or type(row["video_count"]) is not int or row["video_count"] < 0):
                    raise ValueError()
                result[label] = {k:row.get(k) for k in ("video_count","total_views")}
            except ERRORS as err:
                result["errors"].append(dict(part=label, error=type(err).__name__))
    prior = result.get("prior", {}).get("video_count")
    if prior and "recent" in result:
        result["post_growth_pct"] = round(100 * (result["recent"]["video_count"] / prior - 1), 2)
    return result


def live_key(run_id, stage, amount):
    run = tracker.read(ROOT, run_id)
    allowed = ["trend.topics"] if stage == "culture" else ["trend." + x for x in PLATFORMS] + ["trend.topics"]
    if (run["finished"] or run["date"] != tracker.local_day() or run["workflow"] != tracker.WORKFLOW
            or not any(tracker.tasks(run)[k]["status"] == "running" for k in allowed)):
        raise ValueError("Start the corresponding manual research step first.")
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
    mode.add_argument("--live", metavar="RUN", help="Run one prepaid request or discovery batch")
    mode.add_argument("--free", action="store_true", help="Read Viral Outliers and Google Trends RSS")
    checks = p.add_mutually_exclusive_group()
    checks.add_argument("--compare-tag")
    checks.add_argument("--lookup", nargs=3, metavar=("PLATFORM","ACTION","QUERY_OR_ID"))
    p.add_argument("--step", type=int, help="Unique check number within this manual run")
    a = p.parse_args(argv)
    now = datetime.now(timezone.utc)
    if a.step is not None and not (a.lookup or a.compare_tag):
        p.error("--step only applies to a single lookup or tag comparison.")
    if a.compare_tag is not None:
        if a.free or (a.live and (not a.step or a.step < 1)):
            p.error("Use a positive --step with a live tag comparison.")
        result = performance(a.compare_tag, now)
        if a.live:
            key = live_key(a.live, "check" + str(a.step), result["credits"])
            result = performance(a.compare_tag, now, lambda url: request(key, url))
    elif a.lookup:
        platform, action, term = a.lookup
        if a.free or platform not in PLATFORMS or action not in ("search","transcript","detail","comments"):
            p.error("Choose a supported platform and search, transcript, detail or comments.")
        path = lookup(platform, action, term)
        if a.live:
            if not a.step or a.step < 1:
                p.error("Give a positive --step for this lookup.")
            key = live_key(a.live, "check" + str(a.step), 1)
            result = request(key, path)["data"]
        else:
            result = dict(path=path, credits=1)
    elif a.free:
        result = free(now)
    elif a.live:
        key = live_key(a.live, "culture", 45)
        result = scan(now, lambda url, body: request(key, url, body))
    else:
        result = dict(credits=45, requests=list(discovery(now)))
    print(json.dumps(result, ensure_ascii=False))
    return 1 if isinstance(result, dict) and result.get("errors") else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ERRORS as err:
        sys.exit("Culture check failed. " + (str(err) if type(err) is ValueError else type(err).__name__))
