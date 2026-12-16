"""Merge targeted search pages and optionally fill missing public Shorts timestamps.

Usage: python3 short_evidence.py [--youtube-dates] page1.json page2.json ...
Each input is an array from a culture.py search. Exclude creator context pages.
Never output raw captions, author data or provider media links.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import urllib.request

import salience


def stamp(t):
    if not isinstance(t, str):
        return None
    try:
        d = datetime.fromisoformat(t.replace('Z', '+00:00'))
        if d.tzinfo:
            return d.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        pass
    return None


def public_date(html, ident):
    # Recommendation cards can contain dates for other videos. Require the first
    # player ID and the public page upload metadata to agree with the publication.
    video = re.search(r'"videoId":"([A-Za-z0-9_-]{11})"', html)
    upload = re.search(r'<meta itemprop="uploadDate" content="([^"]+)"', html)
    published = re.search(r'"publishDate":"([^"]+)"', html)
    if not video or video[1] != ident or not upload or not published:
        return None
    day = stamp(published[1])
    if day and day == stamp(upload[1]):
        return day
    return None


def fetch_date(ident):
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}",ident):
        return None
    try:
        with urllib.request.urlopen("https://www.youtube.com/shorts/"+ident,timeout=12) as response:
            html = response.read(4000000).decode("utf-8","replace")
        return public_date(html,ident)
    except (OSError, ValueError):
        return None


def merge(pages, lookup=None):
    posts = {}
    for i, rows in enumerate(pages, 1):
        if not isinstance(rows, list):
            raise ValueError("Supply raw search result arrays only")
        for row in rows:
            url = row.get("url") or ""
            platform = salience.post_platform(url)
            if not platform or platform != row.get("platform") or "?" in url or "#" in url:
                raise ValueError("Expected a canonical public video URL")
            key = salience.canonical(url)
            if key != (platform, str(row.get("id"))):
                raise ValueError("URL and post ID must match")
            published = stamp(row.get("published_at"))
            record = posts.setdefault(key, dict(platform=platform, url=url, published=None,
                date_source="missing", pages=[], views=(row.get("stats") or {}).get("views")))
            if published and record["date_source"] != "conflict":
                if record["published"] and record["published"][:10] != published[:10]:
                    record.update(published=None, date_source="conflict")
                elif not record["published"]:
                    record.update(published=published, date_source="provider", date_page=i)
            if i not in record["pages"]:
                record["pages"].append(i)
    if lookup:
        missing = [k for k,v in posts.items() if k[0]=="youtube" and v["date_source"]=="missing"]
        with ThreadPoolExecutor(max_workers=3) as pool:
            for key, when in zip(missing, pool.map(lookup,[k[1] for k in missing])):
                if stamp(when):
                    posts[key].update(published=stamp(when),date_source="youtube")
    return list(posts.values())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--youtube-dates",action="store_true")
    p.add_argument("page",nargs="+",type=Path)
    args = p.parse_args()
    print(json.dumps(merge((json.loads(path.read_text()) for path in args.page),
                           fetch_date if args.youtube_dates else None),indent=2))
