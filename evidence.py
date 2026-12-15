"""Compare two independent readings of the same chart. No disk writes or revenue forecasts."""
from collections import Counter
import json
import re
from pathlib import Path
from tempfile import gettempdir

from screen import SIZE
from tracker import tasks, video_id


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate key {key}")
        result[key] = value
    return result


def read(stream):
    return json.load(stream, object_pairs_hook=_unique)


def _moment(vid, minutes, seconds, checks):
    folder = Path(gettempdir()) / "browser-use" / "exports"
    timestamp = (f"{minutes // 60}:{minutes % 60:02d}:{seconds:02d}" if minutes >= 60
                 else f"{minutes}:{seconds:02d}")
    url = f"https://www.youtube.com/watch?v={vid}&t={minutes * 60 + seconds}s"
    if url not in checks:
        exports = list(folder.glob(f"youtube-{vid}-*.txt"))
        checks[url] = "reviewer-supplied"
        for path in exports:
            raw = path.read_text(encoding="utf-8")
            if f"Video ID: {vid}" in raw and f"[{timestamp}]" in raw:
                checks[url] = "caption time matched"
                break
        if exports and checks[url] == "reviewer-supplied":
            raise ValueError(f"Caption start {timestamp} not found for {vid}. Recheck the cited passage.")
    return url


def _codes(reviewer, by_id, checks):
    """Every rank is explicit. Count only positions with two independent source moments."""
    labels, links = {}, {}
    if set(reviewer) != {"reviewer", "support", "contrary", "unknown"}:
        raise ValueError("A reading needs reviewer, support, contrary and unknown.")
    for label in ("support", "contrary", "unknown"):
        group = reviewer[label]
        if label == "unknown":
            if not isinstance(group, list):
                raise ValueError("List every unknown rank.")
            items = [(rank, []) for rank in group]
        else:
            if not isinstance(group, dict):
                raise ValueError("Map each observed rank to source moments.")
            items = group.items()
        for raw, refs in items:
            if not re.fullmatch(r"[1-9][0-9]*", str(raw)) or not 1 <= int(raw) <= SIZE:
                raise ValueError(f"Invalid game rank {raw}")
            rank = int(raw)
            if rank in labels:
                raise ValueError(f"Duplicate rating for rank {rank}")
            labels[rank] = label
            if label == "unknown":
                continue
            if not isinstance(refs, list) or not 2 <= len(refs) <= 3:
                raise ValueError(f"Need two or three sources for rank {rank}")
            sources = {}
            for ref in refs:
                match = re.fullmatch(r"([123])@([0-9]+):([0-5][0-9])", str(ref))
                if not match:
                    raise ValueError("Use slot@minutes:seconds, e.g. 2@1:07")
                slot, mins, secs = match.groups()
                task = by_id[f"g{rank}.v{slot}"]
                if task["status"] != "done" or slot in sources:
                    raise ValueError(f"Missing or repeated source for rank {rank}")
                vid = video_id(task["source"])
                sources[slot] = _moment(vid, int(mins), int(secs), checks)
            links[rank] = list(sources.values())
    if len(labels) != SIZE:
        raise ValueError(f"Each reviewer must classify all {SIZE} ranks. Use unknown for insufficient evidence.")
    return labels, links


def analyze(run, rules):
    """Return provisional evidence to the caller. Never store rules or ratings in run history."""
    if not isinstance(rules, list) or not rules:
        raise ValueError("Supply a nonempty list of candidate principles.")
    by_id = tasks(run)
    genres = {g["rank"]: g["genre"] for g in run["queue"]["queue"]}
    totals = Counter(genres.values())
    results = []
    names = set()
    for rule in rules:
        required = ("principle", "criteria", "exclusions", "alternative", "test")
        if not isinstance(rule, dict) or any(not isinstance(rule.get(k), str) or not rule[k].strip() for k in required):
            raise ValueError("State the principle, criteria, exclusions, alternative and test.")
        key = rule["principle"].strip().casefold()
        if key in names:
            raise ValueError("Duplicate principle")
        names.add(key)
        pair = rule.get("readings")
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(r, dict) for r in pair):
            raise ValueError("Supply exactly two independent readings.")
        people = [r.get("reviewer") for r in pair]
        if not all(isinstance(w, str) and w.strip() for w in people) or len({w.strip().casefold() for w in people}) != 2:
            raise ValueError("Assign distinct reviewers.")
        checks = {}
        (a, left), (b, right) = [_codes(r, by_id, checks) for r in pair]
        groups = {label: [] for label in ("support", "contrary", "unknown", "disputed")}
        for i in sorted(genres):
            groups[a[i] if a[i] == b[i] else "disputed"].append(i)
        support = groups["support"]
        votes = sum(x == "support" for row in (a, b) for x in row.values())
        breadth = Counter(genres[i] for i in support)
        sensitivity = {genre: {"support": len(support) - n, "denominator": len(genres) - totals[genre]}
                       for genre, n in breadth.items() if n == max(breadth.values())}
        refs = {i: sorted(set(left.get(i, []) + right.get(i, []))) for i in sorted(set(left) | set(right))}
        conflicts = {i: {people[0]: dict(label=a[i], links=left.get(i, [])),
                         people[1]: dict(label=b[i], links=right.get(i, []))}
                     for i in groups["disputed"]}
        results.append({
            **{k: rule[k] for k in required}, **groups,
            "counts": {k: len(v) for k, v in groups.items()},
            "support_by_genre": dict(breadth), "denominator": len(genres),
            "genre_sizes": dict(totals), "excluding_largest_supporting_genre": sensitivity,
            "positive_agreement": round(2 * len(support) / votes, 4) if votes else None,
            "scope": ("cross-genre observation" if len(breadth) >= 2 else
                      "one genre" if breadth else "unconfirmed"),
            "sources": refs, "disagreement_details": conflicts,
            "reviewer_supplied_times": [url for url, status in checks.items() if status == "reviewer-supplied"],
        })
    return results
