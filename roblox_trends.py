"""Roblox-first cultural research. The paid short-video validator runs separately."""
import argparse
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import time

import activity
import roblox_phrases as rb
import tracker

DATA = Path(__file__).resolve().parent / ".desk"
LINKS = {"scan":"https://www.roblox.com/charts", "search":"https://www.roblox.com/discover",
         "activity":"https://statroblox.com/ai"}


def save(path, obj):
    tracker.atomic_write(path, json.dumps(obj, ensure_ascii=False, indent=2))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collect(root, progress, pages=None):
    # The Marketplace and game chart lists do not depend on one another.
    def chart_input():
        path = root / "charts.json"
        if not path.exists():
            games, receipts = rb.index(rb.charts())
            save(path, dict(games=games, receipts=receipts))
        return read(path)

    def market_input():
        path = root / "market.json"
        market = read(path) if path.exists() else None
        # A prior explicitly truncated collection cannot satisfy a full scan.
        if market is None or (market.get("hasMore") is not False and
                              (pages is None or pages != market.get("pages"))):
            market = rb.emotes(pages)
            save(path, market)
        return market

    with ThreadPoolExecutor(max_workers=2) as pool:
        independent = pool.submit(market_input)
        chart = chart_input()
        market = independent.result()
    ids = list(chart["games"])
    batches = []
    progress(f'{len(chart["receipts"])} charts, {len(market["items"])} emote positions. Reading {len(ids)} games.')
    for start in range(0,len(ids),50):
        path = root / "metadata" / f"{start}.json"
        if not path.exists():
            if start:
                time.sleep(6.5)
            batch = rb.game_details(ids[start:start+50])
            # Persist only the source fields used by the review.
            save(path, rb.join(batch))
        batches.append(read(path))
        if start % 200 == 0:
            progress(f'Metadata checked for {min(start+50,len(ids))}/{len(ids)} games.')
    games = {}
    for batch in batches:
        for uid, row in batch.items():
            ref = chart["games"][uid]
            if row["place"] != ref["place"] or uid in games:
                raise ValueError("Game ID mismatch or duplicate")
            games[uid] = dict(row, chart_title=ref["title"], chart_titles=ref.get("titles", []),
                              ranks=ref["ranks"])
    if set(games) != set(ids):
        raise ValueError("Incomplete game metadata")
    data = dict(charts=chart["receipts"], games=games, emotes=market)
    results = rb.compare(data)
    save(root / "discovery.json", data)
    save(root / "phrases.json", results)
    market_status = ("More Marketplace pages available." if market.get("hasMore")
                     else "Marketplace exhausted." if market.get("hasMore") is False
                     else "Marketplace coverage unknown.")
    return (f'{len(games)} games on {len(data["charts"])} charts. {results["description_count"]} descriptions. '
            f'{results["distinct_emotes"]} unique emotes in {results["emote_positions"]} positions. '
            f'{len(results["observed_terms"])} observed words and lines. {market_status}')


def search(root, progress, terms):
    discovery = read(root / "discovery.json")
    index = rb.references(discovery, read(root / "phrases.json"), terms)
    chart = discovery["games"]
    found = {}
    for i, (phrase, fields) in enumerate(index.items(), 1):
        progress(f"Roblox search {i}/{len(index)} · {phrase}"[:390])
        path = root / "queries" / (hashlib.sha256(phrase.encode()).hexdigest()+".json")
        if not path.exists():
            if i>1:
                time.sleep(6.5)
            save(path,rb.targeted(phrase))
        data = read(path)
        if data.get("term") != phrase:
            raise ValueError("Cached query disagrees with the observed phrase")
        hits = rb.matches(data)
        game_ids = sorted(set(fields["titles"]) | set(fields["descriptions"]))
        found[phrase] = dict(query=path.name, games=len(data["games"]), matched=len(hits),
                             active=sum((r["playing"] or 0)>0 for r in hits),
                             owners=len({data["games"][r["id"]]["owner"] for r in hits}),
                             hits=hits, observed=fields, discovery={uid:chart[uid]["url"] for uid in game_ids},
                             emotes={aid:"https://www.roblox.com/catalog/" + aid for aid in fields["emotes"]})
    save(root / "search.json",found)
    return (f'{len(found)} targeted phrases. Exact text hits / distinct results · '+
            ', '.join(f'{k} {v["matched"]}/{v["games"]}' for k,v in found.items()))[:397]


def histories(root, progress, ids):
    found = read(root / "search.json")
    allowed = {i for v in found.values() for i in v["discovery"]}
    allowed.update(r["id"] for v in found.values() for r in v["hits"])
    ids = list(dict.fromkeys(ids)) if ids else sorted(allowed)
    if not ids or not set(ids)<=allowed:
        raise ValueError("Pass --game universe IDs from the chart or exact matches for reviewed terms")
    places = {uid: row["place"] for uid, row in read(root / "discovery.json")["games"].items()}
    for term in found.values():
        for uid, game in read(root / "queries" / term["query"])["games"].items():
            if uid in ids:
                places.setdefault(uid, game["place"])
    result, weeks = {}, {}
    observed = datetime.now(timezone.utc)
    for uid in ids:
        progress(f"Checking sampled concurrent players · {uid}")
        result[uid] = activity.history(uid)
        weeks[uid] = activity.weekly_activity(places[uid], observed)
        time.sleep(.6)
    save(root / "activity.json",result)
    save(root / "weekly_activity.json", weeks)
    comparable = sum(v.get("change_pct") is not None for v in weeks.values())
    usable = sum(any(value is not None for value in r["daily"].values()) for r in result.values())
    return (f"{len(ids)}/{len(allowed)} source games checked. {usable}/{len(ids)} with complete Statroblox days. "
            f"{comparable}/{len(ids)} with two comparable CCUCheck weeks. "
            "Game activity only. Social growth requires separate evidence."), usable or comparable


def run(rid, step, *, terms=(), ids=(), pages=None, data=DATA):
    if pages is not None and (step != "scan" or type(pages) is not int or pages < 1):
        raise ValueError("Use a positive --pages limit only with scan")
    key = "trend."+step
    root = tracker.run_folder(data,rid) / "roblox"
    def mark(status, note, **kwargs):
        tracker.mark(data,rid,key,status,worker="Roblox",note=note,**kwargs)
    def progress(note):
        mark("running",note)
        print(note,flush=True)
    with tracker.lock(root / "collect.lock",blocking=False):
        current = tracker.read(data,rid)
        if current.get("workflow")!=tracker.WORKFLOW or current["finished"] or current["date"]!=tracker.local_day():
            raise ValueError("Use an open current-day study")
        progress("Starting Roblox "+step)
        try:
            if step=="scan":
                note = collect(root,progress,pages)
            elif step=="search":
                note = search(root,progress,terms)
            else:
                note, usable = histories(root,progress,ids)
                if not usable:
                    mark("skipped",note)
                    return
            sources = None
            if step == "search":
                # Keep the game IDs separate for activity. Emote-only leads point to the catalog.
                sources = {k: list((v["discovery"] or v["emotes"]).values())
                           for k, v in read(root / "search.json").items()}
            mark("done",note,source=LINKS[step],roblox_sources=sources)
            print(note, flush=True)
        except Exception as exc:
            mark("failed",(type(exc).__name__+" · "+str(exc))[:390],
                 recovery="Review the error and retry this command. Saved source receipts are reusable within this study.")
            raise


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run")
    p.add_argument("step",choices=LINKS)
    p.add_argument("--term",action="append",default=[])
    p.add_argument("--game",action="append",default=[])
    p.add_argument("--pages", type=int, help="Explicit Marketplace page limit. Default follows every cursor.")
    a = p.parse_args()
    run(a.run,a.step,terms=a.term,ids=a.game,pages=a.pages)
