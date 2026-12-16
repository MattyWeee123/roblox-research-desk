"""Check one format selected by the lead. Do not persist judgments or the proposed game."""
from datetime import date
import re
from statistics import median
from urllib.parse import urlsplit

from social import PATHS
import salience


def _text(row, field):
    value = row.get(field)
    if (not isinstance(value, str) or not value.strip() or len(value) > 500
            or "virlo_tkn_" in value or any(ord(c) < 32 for c in value)):
        raise ValueError(f"Provide a short public value for {field}.")
    return value.strip()


def _link(row, *, allow_photos=False):
    url = urlsplit(_text(row, "url"))
    path = url.path.rstrip("/")
    for platform, pattern in PATHS.items():
        if allow_photos and platform == "tiktok":
            pattern = r"/@[\w.-]+/(?:video|photo)/\d+"
        if allow_photos and platform == "instagram":
            pattern = r"/(?:reels?|p)/[\w-]+"
        if (url.scheme == "https" and url.netloc in (f"{platform}.com", f"www.{platform}.com")
                and re.fullmatch(pattern, path)):
            return platform, path.split("/")[-1], f"https://www.{platform}.com{path}"
    raise ValueError("Link to the actual TikTok, YouTube Short or Reel.")


def _count(n):
    return type(n) is int and 0 <= n < 10**15


def _baseline(clip, platform, creator, excluded):
    """Controls are public, same-creator observations at the same elapsed hour."""
    hours = clip.get("age_hours")
    if not _count(hours) or not hours or not _count(clip.get("views")):
        return [], None
    controls = {}
    for other in clip.get("controls", []):
        p, ident, url = _link(other)
        if (p != platform or (p, ident) in excluded
                or _text(other, "creator").lstrip("@").casefold() != creator
                or (platform == "tiktok" and _handle(url) != _handle(clip["url"]))
                or other.get("organic") is not True or other.get("similar_length") is not True
                or not _count(other.get("age_hours")) or other["age_hours"] != hours
                or not _count(other.get("views"))):
            continue
        controls[ident] = dict(url=url, views=other["views"])
    typical = median(x["views"] for x in controls.values()) if controls else None
    return list(controls.values()), typical


def _handle(url):
    return urlsplit(url).path.split("/")[1].casefold()


def analyze(run, review):
    """Separate format discovery, independent Roblox use and observed relative performance."""
    if not isinstance(review, dict) or not isinstance(review.get("clips"), list):
        raise ValueError("Provide one format review with a clips array.")
    steps = {t["id"]: t for stage in run["stages"] for t in stage["tasks"]}
    if "trend.formats" not in steps:
        raise ValueError("This run predates format discovery.")
    name = _text(review, "name")
    source = _text(review, "source")
    platforms = salience.allowed(run.get("workflow"))
    if platforms and salience.post_platform(source) not in platforms:
        raise ValueError("Link an eligible short-form video for the format.")
    url = urlsplit(source)
    if url.scheme != "https" or not url.hostname or url.username is not None or url.password is not None:
        raise ValueError("Provide a public HTTPS format source.")
    # Keep the mapping in the caller's context only. A high view count cannot supply it.
    mapping = {field: _text(review, field) for field in ("constant", "swap", "hook", "action", "payoff")}
    current, previous = (review.get(k) for k in ("creators_7d", "creators_prev_7d"))
    if any(n is not None and not _count(n) for n in (current, previous)):
        raise ValueError("Weekly creator counts must be non-negative integers or null.")
    today = date.fromisoformat(run["date"])
    reasons = []
    if steps["trend.formats"]["status"] != "done" or review.get("as_of") != run["date"]:
        reasons.append("No current format discovery receipt")
    if current is None or previous is None or current <= previous:
        reasons.append("Weekly creator growth unconfirmed")
    clips = review["clips"]
    if any(not isinstance(c, dict) or not isinstance(c.get("controls", []), list)
           or any(not isinstance(x, dict) for x in c.get("controls", [])) for c in clips):
        raise ValueError("Use objects for clips and their baseline controls.")
    # _baseline also requires each control to be on its example's platform.
    if platforms and any(salience.post_platform(c.get("url")) not in platforms for c in clips):
        raise ValueError("Use eligible short-form videos for examples.")
    links = [_link(c) for c in clips]
    excluded = {(p, vid) for p, vid, _ in links}
    examples, seen, handles, creators, wins = [], set(), set(), set(), set()
    for clip, (platform, vid, link) in zip(clips, links):
        creator = _text(clip, "creator").lstrip("@").casefold()
        if not creator:
            raise ValueError("Identify the independent creator behind each handle.")
        identities = {(platform, creator)}
        if platform == "tiktok":
            identities.add((platform, _handle(link).lstrip("@")))
        if (steps.get("trend." + platform, {}).get("status") != "done"
                or clip.get("filter") not in ("direct", "exact")
                or not all(clip.get(k) is True for k in ("roblox", "original", "organic", "matches"))
                or not isinstance(clip.get("date"), str)
                or not 0 <= (today - date.fromisoformat(clip["date"])).days < 7
                or (platform, vid) in seen or handles.intersection(identities)):
            continue
        seen.add((platform, vid))
        handles.update(identities)
        creators.add(creator)
        controls, typical = _baseline(clip, platform, creator, excluded)
        ratio = clip["views"] / typical if typical else None
        if ratio is not None and ratio > 1:
            wins.add(creator)
        examples.append(dict(creator=creator, platform=platform, url=link, date=clip["date"],
                             baseline=typical, controls=controls, ratio=ratio))
    if not clips or len(examples) != len(clips):
        reasons.append("Missing or unmatched clip evidence")
    if creators != wins:
        reasons.append("Matched creator comparisons are incomplete or mixed")
    receipt = dict(name=name, creators_7d=current, creators_prev_7d=previous,
                   creator_count=len(creators), compared=sum(x["ratio"] is not None for x in examples),
                   above_baseline=sum(x["ratio"] is not None and x["ratio"] > 1 for x in examples),
                   links=[x["url"] for x in examples])
    return dict(status="unverified" if reasons else "verified", source=source, receipt=receipt,
                mapping=mapping, reasons=reasons, examples=examples, excluded=len(clips)-len(examples))
