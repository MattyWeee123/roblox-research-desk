"""Validate source provenance and describe a reviewed sample without a viral verdict."""
from collections import Counter
from datetime import date, timedelta
from urllib.parse import parse_qs, unquote, urlsplit

VERSION = "manual-culture-v12"
REVIEWER_PICK = "manual-culture-v11"
ARCHIVE = "manual-culture-v10"
SOCIAL_ONLY = "manual-culture-v9"
PREVIOUS = "manual-culture-v8"
PLATFORMS = ("tiktok", "instagram", "youtube")


def allowed(workflow):
    if workflow in (VERSION, REVIEWER_PICK, ARCHIVE, SOCIAL_ONLY):
        return PLATFORMS
    if workflow == PREVIOUS:
        return ("tiktok", "instagram")
    return ()


# Normalize common aliases before counting. Reviewers reconcile other synonyms.
ALIASES = {
    "food": "cooking", "food and cooking": "cooking", "home cooking": "cooking",
    "recipe recreation": "recipe", "recipes": "recipe", "recreation of recipe": "recipe",
    "sketch comedy": "comedy", "humour": "comedy", "humor": "comedy",
    "skit": "sketch", "skits": "sketch", "parodies": "parody",
}


def category(label):
    label = normal(label)
    return ALIASES.get(label, label)


def normal(v):
    return " ".join(v.casefold().split())


def post_platform(url):
    """Accept a TikTok video, Instagram Reel or YouTube Short."""
    from format_evidence import _link
    try:
        platform, _, _ = _link({"url": url})
    except ValueError:
        return None
    return platform if platform in PLATFORMS else None


def measured_platform(data):
    """An exact comparison needs one named platform and a corresponding source."""
    platform = data.get("platform")
    if platform not in PLATFORMS:
        return None
    url = urlsplit(data["source"])
    host = url.hostname
    if host in (platform+".com", "www."+platform+".com") and url.path.strip("/"):
        return platform
    if host in ("api.virlo.ai", "virlo.ai", "dev.virlo.ai") and platform in url.path.split("/"):
        return platform
    return None


def _site(url):
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    for site, domains in (("youtube", ("youtube.com", "youtu.be")),
                          ("tiktok", ("tiktok.com", "ttanon.com")),
                          ("instagram", ("instagram.com",)),
                          ("reddit", ("reddit.com", "redd.it"))):
        if any(host == d or host.endswith("." + d) for d in domains):
            return site
    return host.removeprefix("www.")


def canonical(url):
    parsed = urlsplit(url)
    path = unquote(parsed.path).rstrip("/")
    site = _site(url)
    if site == "youtube":
        ident = path.split("/")[-1] if path.startswith("/shorts/") else (
            parse_qs(parsed.query).get("v", [""])[0] or path.split("/")[-1])
        return site, ident
    if site in {"tiktok", "instagram"}:
        return site, path.split("/")[-1]
    return site, path.casefold()


def identity(clip, public, *, focused=False):
    """Only reviewed clips with public receipts and distinct creative work."""
    from format_evidence import _text
    if not (clip.get("basis") in ("transcript", "playback", "on_screen")
            and clip.get("second_check") is True and clip.get("conflict") is False):
        return None
    try:
        fields = {k: _text(clip, k) for k in ("work", "owner", "use", "context", "evidence")}
    except ValueError:
        return None
    source = fields["evidence"]
    if focused and not post_platform(source):
        return None
    if not public(source) or not urlsplit(source).path.strip("/"):
        return None
    if _site(source) in ("youtube", "instagram", "tiktok") and canonical(source) != canonical(clip["url"]):
        return None
    if _site(source) == "tiktok" and (unquote(urlsplit(source).path).rstrip("/").casefold()
                                     != urlsplit(clip["url"]).path.rstrip("/").casefold()):
        return None
    for k in ("work", "owner", "use"):
        fields[k] = normal(fields[k]).lstrip("@")
        if fields[k] in ("", "unknown", "other", "n/a"):
            return None
    fields["use"] = category(fields["use"])
    return fields


def _source(row, subject, end, public, discovery=False):
    from format_evidence import _text
    if not isinstance(row, dict):
        return None
    try:
        url = _text(row, "url")
        day = date.fromisoformat(_text(row, "date"))
        same = normal(_text(row, "subject")) == normal(subject)
        detail = _text(row, "context")
    except ValueError:
        return None
    if (not public(url) or (not discovery and not urlsplit(url).path.strip("/")) or not same
            or not end - timedelta(days=7) <= day <= (end if discovery else end - timedelta(days=1))
            or row.get("flags") != []):
        return None
    if discovery:
        if row.get("open_search") is not True:
            return None
    elif not all(row.get(k) is True for k in ("original", "independent", "exact")):
        return None
    return dict(url=url, date=day.isoformat(), context=detail, site=_site(url))


def audit(review, posts, end, public, *, platforms=(), roblox_links=None):
    """Describe each platform separately for the completed week before end."""
    focused = bool(platforms)
    subject = review["topic"]["name"]
    reasons = []
    first = _source(review.get("discovery"), subject, end, public, True)
    other = None
    if focused:
        if post_platform(review["source"]) not in platforms or not public(review["source"]):
            reasons.append("Link the subject to an eligible short-form video")
        if roblox_links is not None:
            import re
            if not first or first["url"] not in roblox_links or not re.fullmatch(
                    r"https://www\.roblox\.com/games/[1-9][0-9]*",first["url"]):
                first = None
                reasons.append("Discovery must match this subject and game in the initial Roblox scan")
        elif first and post_platform(first["url"]) not in platforms:
            first = None
    elif review.get("corroboration") is not None:
        # Older reviews can attach a separate source. Validate the link if supplied.
        other = _source(review["corroboration"], subject, end, public)
        used = {canonical(review["source"])}
        for p in posts:
            used.update((canonical(p["url"]), canonical(p["evidence"])))
        if (not other or (first and first["site"] == other["site"])
                or canonical(other["url"]) in used):
            other = None
            reasons.append("The supplied corroborating source is invalid or duplicated")
    if not first:
        reasons.append("Missing a dated, unprompted discovery source")
    if review.get("adverse_review") is not True or review.get("unresolved") != []:
        reasons.append("Missing adverse review or unresolved contradictory evidence")
    if review["topic"].get("flags") != []:
        reasons.append("The topic needs an explicit source check")
    if review["topic"].get("kind") not in ("object", "event", "phrase", "phenomenon",
                                            "character", "person", "story", "meme", "activity"):
        reasons.append("Identify a specific subject, separate from the marketing format")

    groups = {}
    for platform in sorted({p["platform"] for p in posts}):
        rows = [p for p in posts if p["platform"] == platform]
        by_date = {}
        for post in rows:
            day = by_date.setdefault(post["date"], dict(creators=0, plays=0))
            day["creators"] += 1
            day["plays"] += post["views"]
        plays = sum(p["views"] for p in rows)
        groups[platform] = dict(
            creators=len(rows), dates=len(by_date), latest=max(by_date), by_date=by_date,
            communities=dict(Counter(p["community"] for p in rows)),
            uses=len({p["use"] for p in rows}), plays=plays,
            plays_without_biggest=plays - max(p["views"] for p in rows))
    return dict(start=str(end-timedelta(days=7)), end=str(end-timedelta(days=1)),
                discovery=first, corroboration=other, groups=groups), reasons
