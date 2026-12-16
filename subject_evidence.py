"""Read historical subject reviews and summarize their dated source receipts.

Reviewed/incomplete describes the evidence workflow. The reviewer cannot vote
a subject into a viral category and the counters never make that judgment.
"""
import salience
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
    if end != day:
        return None
    return dict(metric=metric, period_days=7, period_end=end.isoformat(),
                previous=previous, current=current,
                change_pct=100 * (current - previous) / previous if previous else None)


def _culture_post(clip, platform):
    # The community is the creator's usual subject area, distinct from
    # the service or the format used for this post.
    views = clip.get("views")
    if (not _count(views) or clip.get("flags") != []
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
    communities = sorted({post["community"] for post in posts})
    return dict(basis="culture", communities=communities, community_count=len(communities),
                days=len({post["date"] for post in posts}), platforms=sorted(totals),
                platform_views=dict(totals), growth=_comparison(topic, day))


def _legacy_metrics(topic, now):
    """Preserve dated provider observations without treating them as proof of growth."""
    if topic.get("basis") == "weekly_creators":
        current, previous = topic.get("creators_7d"), topic.get("creators_prev_7d")
        if _count(current) and _count(previous) and topic.get("comparable") is True:
            return dict(creators_7d=current, creators_prev_7d=previous)
        return {}
    if topic.get("basis", "virlo") != "virlo":
        raise ValueError("Use a Virlo topic or comparable weekly creator counts.")
    updated = parsed_time(topic.get("updated_at"))
    detected = parsed_time(topic.get("detected_at"))
    rate = topic.get("views_per_hour")
    if (not updated or not detected or not _count(rate) or not detected <= updated <= now
            or topic.get("flags") != []):
        return {}
    return dict(views_per_hour=rate, detected_at=detected.isoformat(), updated_at=updated.isoformat())


def analyze(run, review, *, now=None):
    steps = {t["id"]: t for stage in run["stages"] for t in stage["tasks"]}
    done = {k for k, step in steps.items() if step["status"] == "done"}
    return _analyze(review, run.get("workflow"), date.fromisoformat(run["date"]), done,
                    now or datetime.now(timezone.utc), require_play=True,
                    roblox_sources=run.get("roblox_sources",{}) if "trend.scan" in steps else None)


def evidence_only(review, *, now=None):
    """Standalone receipt review with no game or dashboard write."""
    now = now or datetime.now(timezone.utc)
    return _analyze(review, salience.VERSION, now.astimezone(LOCAL).date(), None, now,
                    require_play=False)


def _analyze(review, workflow, day, done, now, require_play, roblox_sources=None):
    platforms = salience.allowed(workflow)
    focused = bool(platforms)
    strict = focused or workflow == "manual-culture-v7"
    end = now.astimezone(timezone.utc).date() if strict else day + timedelta(days=1)
    if not isinstance(review, dict) or not isinstance(review.get("topic"), dict):
        raise ValueError("Supply one topic with its dated evidence.")
    if not isinstance(review.get("clips"), list):
        raise ValueError("Supply the reviewed posts in a clips array.")
    topic = review["topic"]
    culture = topic.get("basis") == "culture"
    if (strict or workflow == "manual-culture-v6") and not culture:
        raise ValueError("Use topic.basis='culture' for this study.")
    name, source = _text(topic, "name"), _text(review, "source")
    if not _public_source(source):
        raise ValueError("Link a public HTTPS source for the named subject.")
    source_date = date.fromisoformat(_text(topic, "local_date"))
    reasons = []
    if done is not None and "trend.topics" not in done:
        reasons.append("No subject discovery receipt")
    if source_date != day or now.astimezone(LOCAL).date() != day:
        reasons.append("Subject reading is not current for this study")
    if culture:
        if _normal(str(topic.get("kind"))) in ("format", "content format", "marketing format") or topic.get("flags"):
            reasons.append("The reference is a format or has unresolved source warnings")
    else:
        metrics = _legacy_metrics(topic, now)
        if topic.get("flags"):
            reasons.append("Unresolved source warnings")
    attestations = ("matches", "original", "organic") if culture else ("roblox", "matches", "original", "organic")
    posts, identities, seen = [], set(), set()
    works, receipts = set(), set()
    clips = review["clips"]
    if strict:
        # Prefer the earliest eligible example. Tie-break by link, never by views.
        if not all(isinstance(c, dict) for c in clips):
            raise ValueError("Expected public posts with identified creators.")
        clips = sorted(clips, key=lambda c: (_text(c, "date"), _text(c, "url")))
    for clip in clips:
        if not isinstance(clip, dict):
            raise ValueError("Expected a public post with an identified creator.")
        if focused and salience.post_platform(clip.get("url")) not in platforms:
            continue
        platform, ident, url = _link(clip, allow_photos=not focused)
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
        if ((done is not None and "trend." + platform not in done)
                or _normal(_text(clip, "subject")) != _normal(name)
                or not 1 <= (end - post_date).days <= 7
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
        if strict:
            if focused and "evidence" not in clip:
                clip = dict(clip, evidence=url)
            detail = salience.identity(clip, _public_source, focused=focused)
            if (not detail or detail["work"] in works or detail["owner"] in identities
                    or salience.canonical(detail["evidence"]) in receipts):
                continue
            evidence["community"] = salience.category(evidence["community"])
            receipts.add(salience.canonical(detail["evidence"]))
            aliases.add(detail["owner"])
            works.add(detail["work"])
            evidence.update(detail)
        seen.add((platform, ident))
        identities.update(aliases)
        posts.append(dict(url=url, creator=creator, date=post_date.isoformat(), **evidence))
    if culture:
        metrics = _culture_metrics(topic, posts, end - timedelta(days=1) if strict else day)
        if strict:
            links = None
            if roblox_sources is not None:
                links = roblox_sources.get(_normal(name), [])
                if not {"trend.scan","trend.search"}.issubset(done):
                    reasons.append("Missing Roblox discovery or search")
            audit, failures = salience.audit(review, posts, end, _public_source, platforms=platforms,
                                             roblox_links=links)
            metrics["audit"] = audit
            reasons.extend(failures)
            if metrics["growth"]:
                growth = topic["growth"]
                if (growth.get("period_end") != audit["end"] or not growth.get("subject")
                        or growth.get("exact") is not True or growth.get("complete_days") != 14
                        or not isinstance(growth.get("source"), str)
                        or not _public_source(growth["source"])
                        or (focused and salience.measured_platform(growth) not in metrics["platforms"])):
                    metrics["growth"] = None
                else:
                    metrics["growth"]["source"] = growth["source"]
                    if focused:
                        metrics["growth"]["platform"] = growth["platform"]
    if not posts:
        reasons.append("No reviewed post with a valid source in the study period")
    if require_play and review.get("playable") is not True:
        reasons.append("No independent playable use of the actual subject")
    status = "incomplete" if reasons else "reviewed"
    receipt = dict(name=name, status=status, source_date=source_date.isoformat(),
                   creator_count=len(posts), links=[post["url"] for post in posts],
                   posts=posts, reasons=reasons, **metrics)
    return dict(status=status, receipt=receipt,
                source=source, excluded=len(review["clips"])-len(posts))


if __name__ == "__main__":
    import json
    import sys
    try:
        result = evidence_only(json.load(sys.stdin))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(0 if result["status"] == "reviewed" else 1)
    except (KeyError, TypeError, ValueError) as error:
        sys.exit("Invalid evidence: " + str(error))
