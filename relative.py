"""Compare observed subjects. Keep discovery, matched searches and time series separate."""
from collections import defaultdict
from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import json

from format_evidence import _text
from roblox_phrases import matches, tokens
from salience import PLATFORMS, post_platform

RISING = ("top-trending", "up-and-coming")


def load(path):
    if not path.is_file():
        raise ValueError("Missing source " + path.name)
    return json.loads(path.read_text(encoding="utf-8"))


def order(rows, field, rank):
    """Competition ranks. Alphabetical display within ties, missing observations unranked."""
    last = place = None
    for i, row in enumerate(sorted(rows, key=lambda x: (x[field] is None, -(x[field] or 0), x["term"])), 1):
        if row[field] != last:
            place, last = i, row[field]
        row[rank] = place if row[field] is not None else None
    return sorted(rows, key=lambda x: (x[rank] is None, x[rank], x["term"]))


def keyed(rows):
    result = {}
    for row in rows:
        term = _text(row, "term").casefold()
        if term in result:
            raise ValueError("Repeated subject: " + term)
        result[term] = row
    return result


def fingerprint(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _lines(game):
    for text in [game["name"], game.get("chart_title"), *game.get("chart_titles", []),
                 game.get("description")]:
        for line in (text or "").splitlines():
            yield " " + " ".join(tokens(line)) + " "


def phrases(term, record):
    variants = record.get("matching_text") or [term]
    if not isinstance(variants, list) or any(not isinstance(v, str) or not tokens(v) for v in variants):
        raise ValueError("List literal aliases separately for " + term)
    return {" " + " ".join(tokens(v)) + " " for v in variants}


def discovery(data, inventory):
    games = data["games"]
    assets = {str(x["id"]): x for x in data["emotes"]["items"]}
    result = []
    for term, record in inventory.items():
        ids, related, emotes = (set(map(str, record.get(k, []))) for k in ("ids", "related", "emotes"))
        if (not (ids or related or emotes) or ids & related or (ids | related) - games.keys()
                or emotes - assets.keys()):
            raise ValueError("Missing, conflicting or unknown source for " + term)
        excludes = record.get("excluded", {})
        if (not isinstance(excludes, dict) or set(excludes) - games.keys()
                or set(excludes) & (ids | related)
                or any(not isinstance(reason, str) or not reason.strip() for reason in excludes.values())):
            raise ValueError("Supply a reason for every distinct excluded universe.")
        direct = [games[i] for i in sorted(ids)]
        rising = [g for g in direct if g["ranks"].keys() & set(RISING)]
        literals = phrases(term, record)
        for g in direct:
            if not any(literal in line for line in _lines(g) for literal in literals):
                raise ValueError(f"Missing literal for {term} in {g['name']}")
        def best(slug):
            return min((g["ranks"][slug] for g in direct if slug in g["ranks"]), default=None)
        links = [g["url"] for g in direct] + ["https://www.roblox.com/catalog/" + a for a in sorted(emotes)]
        result.append(dict(term=term, kind=_text(record, "kind"), note=_text(record, "note"),
                           rising_owner_ids=sorted({g["owner"] for g in rising}),
                           owners=len({g["owner"] for g in rising}), all_owners=len({g["owner"] for g in direct}),
                           players=sum(g["playing"] for g in direct) if direct else None,
                           trending=best(RISING[0]), upcoming=best(RISING[1]), earnings=best("top-earning"),
                           links=links, indirect=[games[k]["url"] for k in sorted(related)],
                           emotes=len(emotes), games=len(direct)))
    order(result, "all_owners", "all_rank")
    return order(result, "owners", "rank")


def weekly_metrics(ranking, observations):
    lookup = keyed(observations)
    if lookup.keys() - {row["term"] for row in ranking}:
        raise ValueError("Weekly term missing from inventory")
    periods = set()
    for row in ranking:
        record = lookup.get(row["term"])
        row.update(weekly=None, delta=None, change_pct=None, weekly_gap="No comparable search")
        if not record:
            continue
        a, b = map(date.fromisoformat, record["weeks"])
        as_of = date.fromisoformat(record["observed"].split("T")[0])
        if a.weekday() or b != a + timedelta(weeks=1) or b + timedelta(weeks=1) > as_of:
            raise ValueError("Use consecutive complete Monday weeks")
        periods.add((str(a), str(b)))
        prev, current = record["raw_counts"]
        total = record.get("total")
        if total is not None and (type(total) is not int or total < 0 or
                                  sum(n for n in (prev, current) if type(n) is int) > total):
            raise ValueError("Weekly counts exceed the search result total.")
        filters = [x.casefold() for x in record["applied"]]
        if (record["issues"] or record["not_applied"] != [] or record["platform"] != "tiktok"
                or any("widen" in x for x in filters) or "tiktok" not in filters
                or "about: " + row["term"] not in filters
                or any(type(n) is not int or n < 0 for n in (prev, current))):
            row["weekly_gap"] = ", ".join(record["issues"]) or "Unmatched search"
            continue
        row.update(weekly=[prev, current], delta=current-prev, weekly_gap=None,
                   change_pct=100*(current-prev)/prev if prev else None)
    if len(periods) > 1:
        raise ValueError("Use the same pair of complete weeks across subjects")
    return list(next(iter(periods), ()))


def game_comparisons(root, reviews):
    searches = load(root / "search.json") if (root / "search.json").exists() else {}
    labels = {(r["term"], str(r["universe"])):r for r in reviews}
    if len(labels) != len(reviews):
        raise ValueError("Duplicate listing classification")
    results = {}
    histories = load(root / "weekly_activity.json") if (root / "weekly_activity.json").exists() else {}
    for term, query in searches.items():
        filename = sha256(term.encode()).hexdigest() + ".json"
        if query["query"] != filename:
            raise ValueError("Search / receipt mismatch")
        data = load(root / "queries" / filename)
        if data["term"] != term or matches(data) != query["hits"]:
            raise ValueError("Search hits do not match the source")
        reps, owners, clusters = [], set(), set()
        for hit in query["hits"]:
            key = term, hit["id"]
            label = labels.pop(key, None)
            game = data["games"][hit["id"]]
            if (not label or type(label["representative"]) is not bool or label["owner"] != game["owner"]
                    or label["ccu"] != game["playing"] or label["url"] != game["url"] or not label["reason"]):
                raise ValueError(f"Missing or incorrect listing review for {key}")
            if not label["representative"]:
                continue
            group = label.get("duplicate_group")
            if not label["meaningful"] or game["owner"] in owners or (group and group in clusters):
                raise ValueError("Repeated or unsupported game representative")
            owners.add(game["owner"])
            clusters.add(group)
            reps.append(game)
        values = [g["playing"] for g in reps]
        paired = []
        for g in reps:
            sample = histories.get(g["id"], {})
            points = sample.get("hourly_means", [])
            if str(sample.get("place_id")) != str(g["place"]):
                continue
            if len(points) == 7*24*2 and all(type(n) in (int,float) and n >= 0 for n in points):
                paired.append(g["id"])
        results[term] = dict(paired_games=paired, histories_attempted=sum(g["id"] in histories for g in reps),
                             owners=len(owners), players=sum(values), active=sum(bool(x) for x in values),
                             without_largest=sum(values)-max(values, default=0), links=[g["url"] for g in reps])
    if labels:
        raise ValueError("Review outside the search receipts")
    return results


def accounts(social, end=None):
    pages, posts = social.get("pages", {}), social.get("posts", [])
    counts = defaultdict(set)
    seen = set()
    for page in pages.values():
        if (page["platform"] not in PLATFORMS or type(page["active"]) is not int or
                type(page.get("rows")) is not int or not 0 <= page["active"] <= page["rows"]):
            raise ValueError("Invalid page coverage")
        counts[page["lead"]].add(page["platform"])
    totals = {}
    for term, platforms in counts.items():
        totals[term] = dict(social={p:0 if p in platforms else None for p in PLATFORMS},
                            accounts=None, inclusive=None, social_links=[])
    handles = defaultdict(set)
    direct, inclusive = defaultdict(dict), defaultdict(set)
    reviewed = defaultdict(int)
    first_page = defaultdict(set)
    for post in posts:
        term, platform, url = post["term"], post["platform"], post["url"]
        if (platform not in counts[term] or post_platform(url) != platform or (term, url) in seen):
            raise ValueError("Missing or duplicated social source")
        if (end is None or not post.get("date") or
                not end - timedelta(weeks=1) <= date.fromisoformat(post["date"]) < end):
            raise ValueError("Post date missing or outside the study week")
        if post.get("date_origin") not in ("initial", "supplemental", "youtube"):
            raise ValueError("Record how the date was established")
        seen.add((term, url))
        reviewed[term, platform] += 1
        if post["status"] not in {"direct", "uncertain", "excluded"}:
            raise ValueError("Unknown social classification")
        handle = (post.get("creator") or "").strip().casefold().lstrip("@")
        account = post.get("account_id") or handle
        if not account or post["status"] == "excluded":
            continue
        identity = post.get("shared_owner") or (platform, account)
        inclusive[term].add(identity)
        if post["status"] == "direct":
            handles[term, platform].add(account)
            direct[term].setdefault(identity, url)
            if post["date_origin"] == "initial":
                first_page[term].add(identity)
    for term, platforms in counts.items():
        for platform in platforms:
            expected = sum(q["active"] for q in pages.values()
                           if q["lead"] == term and q["platform"] == platform)
            if reviewed[term, platform] != expected:
                raise ValueError("Missing post reviews for " + term)
    depths = {t: {p:sum(x["platform"]==p and x["lead"]==t for x in pages.values())
                  for p in PLATFORMS} for t in counts}
    for term, row in totals.items():
        for platform in counts[term]:
            row["social"][platform] = len(handles[term, platform])
        if all(depths[term].values()):
            row["social_links"] = list(direct[term].values())
            row["accounts"] = len(direct[term])
            row["initial_dates_only"] = len(first_page[term])
            row["inclusive"] = len(inclusive[term])
        row["page_depth"] = list(depths[term].values())
    return totals


def coverage(data, catalog):
    """Audit literal omissions without assuming they are culturally relevant."""
    by_word = defaultdict(list)
    claimed = set()
    for term, row in catalog.items():
        named = {str(uid) for field in ("ids", "related") for uid in row.get(field, [])}
        claimed.update(named)
        named.update(row.get("excluded", {}))
        for needle in phrases(term, row):
            by_word[needle.split()[0]].append((needle, term, named))
    hits = defaultdict(set)
    rising, direct = set(), {str(uid) for row in catalog.values() for uid in row.get("ids", [])}
    for uid, g in data["games"].items():
        if set(RISING).intersection(g["ranks"]):
            rising.add(uid)
        for line in _lines(g):
            for word in set(line.split()).intersection(by_word):
                for literal, term, named in by_word[word]:
                    if uid not in named and literal in line:
                        hits[term].add(uid)
    return dict(whole_games=len(data["games"]), rising_games=len(rising),
                rising_direct=len(rising & direct), rising_any=len(rising & claimed),
                unclassified_rising_games=sorted(rising - claimed),
                unresolved={k: sorted(v) for k, v in sorted(hits.items())},
                unresolved_rising={k: sorted(v & rising) for k, v in sorted(hits.items()) if v & rising})


def rank_roblox(root, candidates):
    """This is the only selection path. Its inputs contain no social measurements."""
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("Supply the complete sourced candidate inventory")
    catalog = keyed(candidates)
    data = load(root / "discovery.json")
    ranking = discovery(data, catalog)
    leaders = [r["term"] for r in ranking if r["rank"] == 1 and r["rising_owner_ids"]]
    decision = dict(leaders=leaders, selected=leaders[0] if len(leaders) == 1 else None,
                    owners=ranking[0]["owners"], status=("tie" if len(leaders) > 1 else
                                                       "single" if leaders else "no_observation"))
    audit = coverage(data, catalog)
    binding = dict(source=fingerprint(data), inventory=fingerprint(catalog),
                   result=fingerprint(ranking), decision=decision)
    return dict(selection=decision, ranking=ranking, coverage=audit, binding=binding,
                digest=fingerprint(binding))


def describe(decision):
    if not decision["leaders"]:
        return "No rising-chart owner was observed for any reviewed subject. No selection."
    names = ", ".join(decision["leaders"])
    metric = str(decision["owners"]) + " distinct listed owner" + ("s" if decision["owners"] != 1 else "")
    if decision["status"] == "tie":
        return f"{names} tied for first with {metric} each on the two rising charts. No single subject selected."
    return f"{names} led the reviewed subjects with {metric} on the two rising charts. Cultural relevance requires separate evidence."


def validation(roblox, measurements, comparison):
    """Attach observations only. A missing result, decline or tie never selects another row."""
    by_term = {r["term"]:r for r in comparison}
    out = []
    for r in measurements:
        if r["term"] not in roblox["selection"]["leaders"]:
            continue
        other = by_term.get(r["term"], {})
        out.append(dict(term=r["term"], weekly=r["weekly"], gap=r["weekly_gap"],
                        accounts=other.get("accounts"), by_platform=other.get("social"),
                        initial_dates_only=other.get("initial_dates_only")))
    return out


def render_report(receipt):
    """The official decision is generated here. Free-text design notes are separate."""
    if not receipt:
        return "# Decision unavailable\n\nNo Roblox comparison was recorded. No selection.\n"
    sections = ["# Roblox subject comparison", "", describe(receipt["selection"]), "",
                "Ranking counts each listed owner once across Top Trending and Up & Coming.",
                "The inventory and aliases are reviewer judgments. Virlo cannot change the order or break a tie.",
                "", "## Validation of chart leaders", ""]
    for v in receipt["validation"]:
        pair = v["weekly"]
        weekly = (f"{pair[0]} → {pair[1]}" if pair is not None else "unknown")
        count = v["accounts"] if v["accounts"] is not None else "unknown"
        sections.append(f"- {v['term']} · TikTok library matches {weekly} · direct accounts in matched pages {count}")
        if v["initial_dates_only"] is not None and v["initial_dates_only"] != v["accounts"]:
            sections.append(f"  Using original page dates alone gives {v['initial_dates_only']} accounts.")
    if receipt["weeks"]:
        sections.extend(["", "UTC weeks beginning " + " and ".join(receipt["weeks"]) + "."])
    eligible = [r for r in receipt["comparison"] if r["owners"] is not None]
    if eligible:
        sections.extend(["", "## Two complete weeks of player history", ""])
        for r in eligible:
            sections.append(f"- {r['term']} · {len(r['paired_games'])} of {r['owners']} representative games")
    c = receipt["coverage"]
    sections.extend(["", f"{len(receipt['ranking'])} reviewed subjects. {c['rising_direct']} of {c['rising_games']} rising-chart games have direct labels.",
                     "These observations do not establish virality or predict earnings.", "",
                     "Roblox input and ranking fingerprint `" + receipt["digest"] + "`", ""])
    return "\n".join(sections)


def analyze(root, review, *, locked=None):
    if not isinstance(review, dict) or set(review) - {"candidates", "games", "weekly", "social"}:
        raise ValueError("Use evidence only. Analyst picks, summaries and rank overrides are prohibited.")
    roblox = rank_roblox(root, review.get("candidates"))
    if locked is not None and roblox["digest"] != locked:
        raise ValueError("Roblox inputs or rankings changed after the lock")
    ranking = deepcopy(roblox["ranking"])
    catalog = keyed(review["candidates"])
    weeks = weekly_metrics(ranking, review.get("weekly", []))
    games = game_comparisons(root, review.get("games", []))
    data = load(root / "discovery.json")
    chart_dates = [date.fromisoformat(c["at"].split("T")[0]) for c in data.get("charts", []) if c.get("at")]
    end = min(chart_dates, default=None)
    socials = accounts(review.get("social", {}), end)
    if (games.keys() | socials.keys()) - catalog.keys():
        raise ValueError("Include every searched subject in the inventory.")
    comparison = []
    for row in ranking:
        term = row["term"]
        if term not in games and term not in socials:
            continue
        extra = games.get(term, dict(owners=None, players=None, without_largest=None, links=[]))
        coverage = socials.get(term, dict(social={p:None for p in PLATFORMS}, accounts=None, inclusive=None))
        comparison.append(dict(term=term, weekly=row["weekly"], **extra, **coverage))
    groups = defaultdict(list)
    for row in comparison:
        groups[tuple(row.get("page_depth", []))].append(row)
    if len([depth for depth in groups if depth and all(depth)]) > 1:
        raise ValueError("Use matching search effort for social ranks. Store supplemental pages separately.")
    comparison = order(comparison, "owners", "rank")
    receipt = dict(**{k:roblox[k] for k in ("selection", "coverage", "binding", "digest")},
                   name=roblox["selection"]["selected"], basis="relative",
                   summary=describe(roblox["selection"]), weeks=weeks,
                   social_window_end_exclusive=end.isoformat() if end else None,
                   validation=validation(roblox, ranking, comparison),
                   ranking=ranking, comparison=comparison)
    return dict(status="ranked", receipt=receipt, source="https://www.roblox.com/charts")


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description="Replay a local comparison without any network or dashboard writes.")
    parser.add_argument("root", type=Path, help="Folder with discovery, searches and queries")
    parser.add_argument("review", type=Path, help="Original labels and social observations")
    args = parser.parse_args()
    review = load(args.review)
    result = rank_roblox(args.root, review) if isinstance(review, list) else analyze(args.root, review)
    print(json.dumps(result, indent=2, ensure_ascii=False))
