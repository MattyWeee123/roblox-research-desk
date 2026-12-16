"""On-demand secondary lists of short-form posts. No paid requests or transcript storage.

These are leads. A chart rank, a URL pattern or a partial title cannot verify a post.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone
from html import unescape
import http.client
import json
import re
import time

from salience import PLATFORMS, canonical, post_platform
import tracker
import viewlify

BUZZ = "https://beta.buzzlytics.io/data/most-viewed/"
CHART = "https://chartslist.com/youtube/shorts/"
NAMES = dict(tiktok="TikToks", instagram="Instagram Reels", youtube="YouTube Shorts")


def _read(url):
    # Only these fixed public chart pages. Ignore redirects, page scripts and media.
    host, path = url[8:].split("/", 1)
    if host not in ("beta.buzzlytics.io", "chartslist.com"):
        raise ValueError("Unknown chart")
    conn = http.client.HTTPSConnection(host, timeout=15)
    try:
        conn.request("GET", "/" + path, headers={"User-Agent":"ResearchDesk/1.0 (on-demand chart review)"})
        res = conn.getresponse()
        content = res.read(1_000_001)
        if res.status != 200 or len(content) > 1_000_000:
            raise ValueError("Chart unavailable")
        return content.decode("utf-8")
    finally:
        conn.close()


def _items(html, name):
    entries = (json.loads(s) for s in re.findall(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.S))
    listing, = [x for x in entries if x.get("@type") == "ItemList" and x.get("name") == name]
    items = listing["itemListElement"]
    if not items or len(items) != listing["numberOfItems"]:
        raise ValueError("Incomplete chart")
    for index, item in enumerate(items, 1):
        if (item["position"] != index or not isinstance(item["name"], str)
                or not isinstance(item["url"], str)):
            raise ValueError("Bad chart item")
    return items


def buzz(now, platform):
    url = BUZZ + platform
    html = _read(url)
    stamp = re.search(r"Updated ([A-Z][a-z]{2} \d{1,2}, \d{4})", html)
    if not stamp:
        raise ValueError("Missing chart date")
    day = datetime.strptime(stamp[1], "%b %d, %Y").date()
    if day > now.astimezone(timezone.utc).date():
        raise ValueError("Chart dated in the future")
    rows = _items(html, "Most-viewed " + NAMES[platform] + " this week")
    return [dict(platform=platform, url=r["url"], title=r["name"][:240], rank=r["position"],
                 chart_date=str(day), source_url=url) for r in rows if post_platform(r["url"]) == platform]


def shorts(now):
    """Read every advertised worldwide page, with the site's five-second delay."""
    rows, seen = [], set()
    page, pages, snapshot = 1, 1, None
    while page <= pages:
        if page > 1:
            time.sleep(5.2)
        source = CHART if page == 1 else CHART + str(page) + "/"
        html = _read(source)
        stamp = re.search(r"Updated (\d{4}-\d\d-\d\d \d\d:\d\d) UTC", html)
        pager = re.search(r'pager-info">Page (\d+) of (\d+)<', html)
        count = re.search(r"the ([\d,]+) most viewed Shorts published in the past 7 days", html)
        if not stamp or not pager or not count or int(pager[1]) != page:
            raise ValueError("Unrecognized Shorts chart")
        when = datetime.strptime(stamp[1], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        header = (when, int(pager[2]), int(count[1].replace(",", "")))
        if page == 1:
            snapshot, pages = header, header[1]
        if header != snapshot or when > now or pages < 1 or pages > header[2]:
            raise ValueError("Mixed, invalid or future chart")
        items = _items(html, "Trending YouTube Shorts worldwide")
        cards = re.findall(r'<a class="sc" href="/youtube/video/([\w-]{11})/[^"]*">(.*?)</a>', html, re.S)
        if len(cards) != len(items):
            raise ValueError("Missing Shorts cards")
        for item, (ident, card) in zip(items, cards):
            rank = len(rows) + 1
            if (not item["url"].startswith("https://chartslist.com/youtube/video/" + ident + "/")
                    or ident in seen or f'class="sr">#{rank}<' not in card):
                raise ValueError("Duplicate or mismatched Shorts rank")
            seen.add(ident)
            author = re.search(r"<small>([^<]*)</small>", card)
            views = re.search(r'class="sv">([^<]*)<', card)
            rows.append(dict(platform="youtube", url="https://www.youtube.com/shorts/" + ident,
                             creator=unescape(author[1])[:100] if author else None, rank=rank,
                             title=item["name"][:240], views_label=views[1] if views else None,
                             chart_date=when.isoformat(), source_url=source))
        page += 1
    if len(rows) != snapshot[2]:
        raise ValueError("Partial chart")
    return rows


def sources(now, root):
    """Cache only same-day public leads. Never repeat an MCP preview batch on failure."""
    day = now.astimezone(timezone.utc).date()
    path = root / "shortlists" / str(day)
    providers = {"viewlify": lambda: viewlify.collect(now),
                 **{"buzzlytics_"+p: (lambda p=p: buzz(now,p)) for p in PLATFORMS},
                 "chartslist": lambda: shorts(now)}
    results, errors, reused = {}, [], []
    for key, fetch in providers.items():
        target = path / (key + ".json")
        try:
            with tracker.lock(target.with_suffix(".lock")):
                if target.exists():
                    memo = json.loads(target.read_text(encoding="utf-8"))
                    reused.append(key)
                else:
                    memo = dict(as_of=now.isoformat(), rows=None)
                    if key == "viewlify":
                        tracker.atomic_write(target,json.dumps(memo))
                    memo["rows"] = fetch()
                    tracker.atomic_write(target,json.dumps(memo,ensure_ascii=False))
                if not isinstance(memo["rows"],list) or not memo["rows"]:
                    raise ValueError("No leads")
                results[key] = memo
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, http.client.HTTPException):
            errors.append(key)
    return results, errors, reused


def merge(platforms, data):
    """Count each platform/video ID once. Owner and creative-work checks follow separately."""
    known, counts, extra, credited = set(), Counter(), [], {}
    def add(row):
        platform = row.get("platform")
        if platform not in PLATFORMS or post_platform(row.get("url")) != platform:
            return False
        key = canonical(row["url"])
        if key in known:
            return False
        known.add(key)
        counts[platform] += 1
        return True

    for platform in PLATFORMS:
        for row in platforms.get(platform, {}).get("videos", {}).get("videos", []):
            if row.get("platform") == platform:
                add(row)
    primary = {p:counts[p] for p in PLATFORMS}
    for source, memo in data.items():
        before = len(extra)
        for row in memo["rows"]:
            if add(row):
                extra.append(dict(row, provider=source))
        credited[source] = dict(checked=memo["as_of"], rows=len(memo["rows"]), added=len(extra)-before)
    return dict(status="leads_only", virlo=primary, unique={p:counts[p] for p in PLATFORMS},
                sources=credited, extra=extra, total=len(known),
                warning="Different time windows. Confirm each original, date and owner. These are candidate links only.")


def supplement(platforms, now, root):
    data, errors, cached = sources(now, root)
    return dict(merge(platforms, data), gaps=errors, cached=cached)
