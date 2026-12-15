"""Check social salience separately from whether a reference is playable.

Reviewers check meaning, community, ownership and reach. The desk checks
dates and public receipts. Legacy studies retain their old growth rule.
"""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from ipaddress import ip_address
from urllib.parse import parse_qsl, urlsplit

from format_evidence import _count, _handle, _link, _text
from screen import LOCAL
from social import parsed_time


def _normal(name):
    return " ".join(name.casefold().split())


def _public_source(source):
    link = urlsplit(source)
    host = (link.hostname or "").rstrip(".")
    if (link.scheme != "https" or not host or link.username is not None
            or host.endswith((".local", ".localhost", ".internal"))
            or any(c.isspace() for c in host)
            or any(key.lower().endswith(("token", "key", "secret", "signature", "password"))
                   for key, _ in parse_qsl(link.query))):
        return False
    try:
        return ip_address(host).is_global
    except ValueError:
        return "." in host


def _comparison(topic, day):
    """Retain only like-for-like counts from consecutive seven-day periods.

    A baseline is optional. No proxy hashtag, ratio from zero or projection
    from sampled views can supply missing growth data.
    """
    data = topic.get("growth")
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("Provide a comparison object or omit growth.")
    current, previous = data.get("current"), data.get("previous")
    metric = data.get("metric")
    if (data.get("comparable") is not True or metric not in ("creators", "videos", "views")
            or not _count(current) or not _count(previous)
            or data.get("period_days", 7) != 7
            or ("subject" in data and _normal(_text(data, "subject")) != _normal(topic["name"]))):
        return None
    end = date.fromisoformat(_text(data, "period_end"))
    if not 0 <= (day - end).days <= 1:
        return None
    return dict(metric=metric, period_days=7, period_end=end.isoformat(),
                previous=previous, current=current,
                change_pct=100 * (current - previous) / previous if previous else None)


def _culture_post(clip, platform):
    # The community is the creator's usual subject area, distinct from
    # the service or the format used for this post.
    views = clip.get("views")
    if (not _count(views) or views == 0 or clip.get("flags") != []
            or clip.get("reviewed") is not True or not clip.get("community")
            or any(clip.get(k) for k in ("is_remix", "is_duplicate", "is_crosspost", "is_sponsored"))):
        return None
    community = _normal(_text(clip, "community"))
    if community in {"unknown", "other", "n/a", "youtube", "instagram", "tiktok",
                     "shorts", "reels", "youtube shorts", "instagram reels"}:
        return None
    return dict(community=community, views=views, platform=platform)


def _culture_metrics(topic, posts, day):
    """Describe a creator-deduplicated sample. Views are not unique people."""
    totals = Counter()
    for post in posts:
        totals[post["platform"]] += post["views"]
    views = sum(totals.values())
    largest = max((post["views"] for post in posts), default=0)
    communities = sorted({post["community"] for post in posts})
    return dict(basis="culture", communities=communities, community_count=len(communities),
                days=len({post["date"] for post in posts}), platforms=sorted(totals),
                platform_views=dict(totals), views=views, remaining_views=views - largest,
                largest_share=largest / views if views else None, growth=_comparison(topic, day))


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
        raise ValueError("Supply one topic with its dated evidence.")
    if not isinstance(review.get("clips"), list):
        raise ValueError("Supply the reviewed posts in a clips array.")
    steps = {t["id"]: t for stage in run["stages"] for t in stage["tasks"]}
    topic = review["topic"]
    culture = topic.get("basis") == "culture"
    if run.get("workflow") == "manual-culture-v6" and not culture:
        raise ValueError("Use topic.basis='culture' for this study.")
    name, source = _text(topic, "name"), _text(review, "source")
    if not _public_source(source):
        raise ValueError("Link a public HTTPS source for the named subject.")
    now = now or datetime.now(timezone.utc)
    day = date.fromisoformat(run["date"])
    source_date = date.fromisoformat(_text(topic, "local_date"))
    reasons = []
    if steps["trend.topics"]["status"] != "done":
        reasons.append("No subject discovery receipt")
    if source_date != day or now.astimezone(LOCAL).date() != day:
        reasons.append("Subject reading is not current for this study")
    if culture:
        if review.get("salient") is not True:
            reasons.append("Reviewer has not confirmed substantial reach for the specific reference")
        if _normal(str(topic.get("kind"))) in ("format", "content format", "marketing format") or topic.get("flags"):
            reasons.append("The reference is a format or has unresolved source warnings")
    else:
        status, metrics = _growth(topic, now)
        if status != "rising":
            reasons.append("A current rise in this subject is unconfirmed")
    attestations = ("matches", "original", "organic") if culture else ("roblox", "matches", "original", "organic")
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
                or clip.get("is_paid") or clip.get("paid_signals")
                or any(clip.get(key) for key in ("is_repost", "is_duet", "is_stitch", "is_eligible_for_commission"))
                or {"paid_or_suspected", "possible_repost_or_remix", "duplicate"}.intersection(flags)
                or not all(clip.get(k) is True for k in attestations)
                or (platform, ident) in seen or identities.intersection(aliases)):
            continue
        evidence = _culture_post(clip, platform) if culture else {}
        if evidence is None:
            continue
        seen.add((platform, ident))
        identities.update(aliases)
        posts.append(dict(url=url, creator=creator, date=post_date.isoformat(), **evidence))
    if culture:
        metrics = _culture_metrics(topic, posts, day)
        if metrics["community_count"] < 2:
            reasons.append("Fewer than two communities with independent creators in the past seven days")
        status = "unconfirmed" if reasons else "salient"
    elif len(posts) < 2:
        reasons.append("Fewer than two independent Roblox creators used this subject in the last seven days")
    if review.get("playable") is not True:
        reasons.append("No independent playable use of the actual subject")
    receipt = dict(name=name, status=status, source_date=source_date.isoformat(),
                   creator_count=len(posts), links=[post["url"] for post in posts],
                   posts=posts, reasons=reasons, **metrics)
    return dict(status="unverified" if reasons else "verified", receipt=receipt,
                source=source, excluded=len(review["clips"])-len(posts))
