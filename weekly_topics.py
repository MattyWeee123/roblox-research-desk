"""Read the most recent pair of full Monday–Sunday counts for one named TikTok search.

Counts refer to matching videos in the provider library, not the TikTok population.
The weekly series is drawn from the provider's full filtered result, never page size.
"""
from datetime import datetime, timedelta, timezone
import argparse
import json
import tracker
import culture
import social


def query(term):
    cleaned = " ".join(term.casefold().split())
    if not cleaned or len(cleaned)>200 or "|" in cleaned or "virlo_tkn_" in cleaned:
        raise ValueError("Use a single public topic.")
    return dict(scope="virlo_library", topics=[cleaned], platforms=["tiktok"], content_types=["video"])


def digest(body, data, now):
    today = now.astimezone(timezone.utc).date()
    monday = today - timedelta(days=today.weekday())
    keys = [str(monday-timedelta(weeks=i)) for i in (2,1)]
    term = body["topics"][0]
    applied = data.get("applied") or []
    issues = []
    filters = [" ".join(a.casefold().split()) for a in applied]
    if not (data.get("not_applied")==[] and "tiktok" in filters and
            "about: "+term in filters and not any("widen" in a for a in filters)):
        issues.append("Exact filter unconfirmed")
    overview = data.get("overview") or {}
    counts = {}
    for row in overview.get("posted_by_week") or []:
        w, count = row.get("week_start"), row.get("videos")
        if w in keys:
            if w in counts or type(count) is not int or count < 0:
                issues.append("Conflicting or invalid weekly totals")
            counts[w] = count
    if any(k not in counts for k in keys):
        issues.append("Missing week")
    if any(x.get("platform")!="tiktok" for x in overview.get("platforms") or []):
        issues.append("Mixed platforms")
    prior, current = [counts.get(k) for k in keys]
    return dict(term=term, observed=now.isoformat(), applied=applied, not_applied=data.get("not_applied"),
                source="https://dev.virlo.ai/docs/search", platform="tiktok", metric="video library matches",
                weeks=keys, raw_counts=[prior,current], issues=issues, total=data.get("total"),
                change_pct=100*(current/prior-1) if not issues and prior else None)


def save_digest(root, step, body, data, now):
    """Retain only the public filter and weekly counts needed for an offline recount."""
    overview = data.get("overview") or {}
    details = dict(applied=data.get("applied"), not_applied=data.get("not_applied"),
                   total=data.get("total"), overview=dict(
                       posted_by_week=[{k:r.get(k) for k in ("week_start", "videos")}
                                       for r in overview.get("posted_by_week") or []],
                       platforms=[{"platform":r.get("platform")} for r in overview.get("platforms") or []]))
    result = digest(body,details,now)
    path = root / "weekly" / f"{step}.json"
    tracker.atomic_write(path,json.dumps(dict(query=body,observed=now.isoformat(),data=details)))
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("topic")
    p.add_argument("--live")
    p.add_argument("--step", type=int)
    a=p.parse_args()
    body=query(a.topic)
    if a.live:
        if not a.step or a.step<1:
            p.error("Provide a unique manual lookup step.")
        key=culture.live_key(a.live,"check"+str(a.step),5)
        root=tracker.run_folder(culture.ROOT,a.live)
        result=save_digest(root,a.step,body,social.request(key,body)["data"],datetime.now(timezone.utc))
    else:
        result=dict(body=body,max_credits=5)
    print(json.dumps(result))
