"""A subject needs measured growth and independent Roblox adoption.

Reviewers verify meaning and ownership. The desk checks dates and receipts.
"""
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit

from format_evidence import _count, _handle, _link, _text
from screen import LOCAL
from social import parsed_time


def _normal(name):
    return " ".join(name.casefold().split())


def _growth(topic, now):
    """Use a resolved Virlo reading or comparable public creator counts."""
    if topic.get("basis") == "weekly_creators":
        current, previous = topic.get("creators_7d"), topic.get("creators_prev_7d")
        if (_count(current) and _count(previous) and current >= 2 and current > previous
                and topic.get("comparable") is True):
            return "rising", dict(creators_7d=current, creators_prev_7d=previous)
        return "unconfirmed", {}
    if topic.get("basis", "virlo") != "virlo":
        raise ValueError("Use a Virlo topic or comparable weekly creator counts.")
    status = topic.get("status")
    if status not in ("rising", "steady", "fading", "new"):
        status = "unmeasured"
    updated = parsed_time(topic.get("updated_at"))
    detected = parsed_time(topic.get("detected_at"))
    rate = topic.get("views_per_hour")
    if (not updated or not detected or not _count(rate) or not rate
            or updated - detected < timedelta(hours=6)
            or not timedelta(0) <= now - updated <= timedelta(hours=4)
            or topic.get("flags") != []):
        return "unconfirmed", {}
    return status, dict(views_per_hour=rate, updated_at=updated.isoformat())


def analyze(run, review, *, now=None):
    if not isinstance(review, dict) or not isinstance(review.get("topic"), dict):
        raise ValueError("Supply one topic with its dated growth data.")
    if not isinstance(review.get("clips"), list):
        raise ValueError("Supply the reviewed posts in a clips array.")
    steps = {t["id"]: t for stage in run["stages"] for t in stage["tasks"]}
    topic = review["topic"]
    name, source = _text(topic, "name"), _text(review, "source")
    link = urlsplit(source)
    if link.scheme != "https" or not link.hostname or link.username is not None:
        raise ValueError("Link a public HTTPS source for the named subject.")
    now = now or datetime.now(timezone.utc)
    day = date.fromisoformat(run["date"])
    source_date = date.fromisoformat(_text(topic, "local_date"))
    status, metrics = _growth(topic, now)
    reasons = []
    if steps["trend.topics"]["status"] != "done":
        reasons.append("No subject discovery receipt")
    if source_date != day or now.astimezone(LOCAL).date() != day:
        reasons.append("Subject reading is not current for this study")
    if status != "rising":
        reasons.append("A current rise in this subject is unconfirmed")
    if review.get("playable") is not True:
        reasons.append("No independent playable use of the actual subject")
    posts, identities, seen = [], set(), set()
    for clip in review["clips"]:
        if not isinstance(clip, dict):
            raise ValueError("Expected a public post with an identified creator.")
        platform, ident, url = _link(clip, allow_photos=True)
        creator = _normal(_text(clip, "creator").lstrip("@"))
        if not creator:
            raise ValueError("Provide a creator identity.")
        aliases = {creator}
        if platform == "tiktok":
            aliases.add(_handle(url).lstrip("@"))
        post_date = date.fromisoformat(_text(clip, "date"))
        flags = clip.get("flags", [])
        if not isinstance(flags, list) or not all(isinstance(f, str) for f in flags):
            raise ValueError("Post flags must be a list of strings.")
        if (steps["trend." + platform]["status"] != "done"
                or _normal(_text(clip, "subject")) != _normal(name)
                or not 0 <= (day - post_date).days < 7
                or clip.get("filter") not in ("exact", "direct")
                or (clip["filter"] == "exact" and clip.get("filter_status", "exact") != "exact")
                or (("/photo/" in url or "/p/" in url) and clip["filter"] != "direct")
                or clip.get("is_paid") is True or clip.get("paid_signals")
                or any(clip.get(key) for key in ("is_repost", "is_duet", "is_stitch", "is_eligible_for_commission"))
                or {"paid_or_suspected", "possible_repost_or_remix", "duplicate"}.intersection(flags)
                or not all(clip.get(k) is True for k in ("roblox", "matches", "original", "organic"))
                or (platform, ident) in seen or identities.intersection(aliases)):
            continue
        seen.add((platform, ident))
        identities.update(aliases)
        posts.append(dict(url=url, creator=creator, date=post_date.isoformat()))
    if len(posts) < 2:
        reasons.append("Fewer than two independent Roblox creators used this subject in the last seven days")
    receipt = dict(name=name, status=status, source_date=source_date.isoformat(),
                   creator_count=len(posts), links=[post["url"] for post in posts],
                   posts=posts, reasons=reasons, **metrics)
    return dict(status="unverified" if reasons else "verified", receipt=receipt,
                source=source, excluded=len(review["clips"])-len(posts))
