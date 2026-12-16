"""Literal references in public Roblox listings. No credentials, schedules or scores.

Discovery has no keyword input. Keep named searches separate, including quoted
queries, whose matches still need local verification. Treat creator text as data.
"""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import http.client
import json
from pathlib import Path
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid

CHARTS = """top-trending up-and-coming trending-in-action trending-in-adventure
trending-in-entertainment trending-in-obby-and-platformer trending-in-party-and-casual
trending-in-puzzle trending-in-roleplay-and-avatar-sim trending-in-rpg trending-in-shooter
trending-in-shopping trending-in-simulation trending-in-sports-and-racing
trending-in-strategy trending-in-survival trending-music-experiences
top-earning top-playing-now most-popular top-revisited top-rated top-paid-access
fun-with-friends learning-and-explore more-when-you-subscribe""".split()
CHART_ENDPOINT = 'https://apis.roblox.com/explore-api/v1/get-sort-content?'
SEARCH_ENDPOINT = 'https://apis.roblox.com/search-api/omni-search?'
GAME_ENDPOINT = 'https://games.roblox.com/v1/games?universeIds='
CATALOG = ('https://catalog.roblox.com/v1/search/items/details?Category=12&Subcategory=39'
           '&SortType=2&SortAggregation=3&Limit=30')
WORLD = {'country=all', 'device=all', 'age=all'}
MAX_RESPONSE = 8_000_000


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def get(url):
    """One retry for rate limits, transient transport errors and server outages."""
    if not url.startswith((CHART_ENDPOINT, SEARCH_ENDPOINT, GAME_ENDPOINT, CATALOG)):
        raise ValueError('Unknown Roblox discovery URL')
    for attempt in range(2):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ValueError('Oversized public response')
            doc = json.loads(raw)
            if not isinstance(doc, dict) or doc.get('errors'):
                raise ValueError('Malformed or failed public response')
            return doc
        except urllib.error.HTTPError as exc:
            if attempt or exc.code not in (429, 500, 502, 503, 504):
                raise
            wait = 62 if exc.code == 429 else 3
            header = (exc.headers or {}).get('Retry-After')
            if header is not None:
                if not str(header).isdigit() or int(header) > 120:
                    raise
                wait = max(wait, int(header))
            time.sleep(wait)
        except (OSError, http.client.IncompleteRead):
            if attempt:
                raise
            time.sleep(3)


def _id(value):
    """Only positive numeric public IDs can be interpolated into URLs or joined."""
    if not re.fullmatch(r'[1-9][0-9]{0,19}', str(value)):
        raise ValueError('Invalid Roblox identifier')
    return str(value)


def _worldwide(filters, subtitle):
    return (set((filters or '').split(',')) == WORLD
            or (not filters and subtitle == 'Results for all devices and locations'))


def charts():
    observations = []
    for slug in CHARTS:
        params = dict(country='all', device='all', sortId=slug, sessionId=str(uuid.uuid4()))
        games, cursors, ids = [], set(), set()
        start = timestamp()
        while True:
            d = get(CHART_ENDPOINT + urllib.parse.urlencode(params))
            f = d.get('appliedFilters')
            if (not _worldwide(f, d.get('subtitle')) or d.get('sortId') != slug
                    or not isinstance(d.get('games'), list) or not d['games']):
                raise ValueError('Unexpected or incomplete chart ' + slug)
            for item in d['games']:
                uid = _id(item['universeId'])
                if item.get('isSponsored') is not False or uid in ids:
                    raise ValueError('Sponsored or duplicate result for ' + slug)
                ids.add(uid)
                games.append(item)
            cursor = d.get('nextPageToken')
            time.sleep(1.1)
            if not cursor:
                break
            if not isinstance(cursor, str) or cursor in cursors:
                raise ValueError('Pagination loop for ' + slug)
            cursors.add(cursor)
            params['pageToken'] = cursor
        print(slug, len(games), file=sys.stderr, flush=True)
        observations.append(dict(slug=slug, observed=start, filters=f, subtitle=d.get('subtitle'),
            description=d.get('topicLayoutData', {}).get('infoText'), games=games))
    return observations


def index(charts):
    """Deduplicate by universe. Chart positions only describe each source list."""
    games, receipts, seen = {}, [], set()
    for record in charts:
        slug = record['slug']
        if (slug not in CHARTS or slug in seen or not record['games']
                or not _worldwide(record.get('filters'), record.get('subtitle'))):
            raise ValueError('Incompatible or repeated chart ' + slug)
        seen.add(slug)
        receipts.append(dict(slug=slug, at=record['observed'], count=len(record['games']),
            filters=record.get('filters') or record['subtitle'], definition=record.get('description'),
            link='https://www.roblox.com/charts?country=all&device=all&sortId=' + slug))
        for rank, item in enumerate(record['games'], 1):
            uid = _id(item['universeId'])
            place = int(_id(item['rootPlaceId']))
            entry = games.setdefault(uid, dict(id=uid, place=place, title=item['name'], titles=[], ranks={}))
            if (item.get('isSponsored') is not False or entry['place'] != place or slug in entry['ranks']
                    or not isinstance(item['name'], str) or not item['name'].strip()):
                raise ValueError('Inconsistent chart row ' + uid)
            if item['name'] not in entry['titles']:
                entry['titles'].append(item['name'])
            entry['ranks'][slug] = rank
    return games, receipts


def emotes(pages=None):
    """Follow provider cursors to exhaustion unless an explicit page limit is given."""
    if pages is not None and (type(pages) is not int or pages < 1):
        raise ValueError('Expected a positive Marketplace page count')
    out, cursors, seen_pages = [], set(), set()
    cursor, page = None, 0
    while pages is None or page < pages:
        if page:
            time.sleep(6)
        d = get(CATALOG + ('&' + urllib.parse.urlencode({'Cursor': cursor}) if cursor else ''))
        at = timestamp()
        page += 1
        if not isinstance(d.get('data'), list) or not d['data']:
            raise ValueError(f'Missing Marketplace records on page {page}')
        ids = tuple(_id(row['id']) for row in d['data'])
        for row in d['data']:
            if (row.get('assetType') != 61 or not isinstance(row.get('name'), str)
                    or not row['name'].strip()):
                raise ValueError(f'Unexpected emote type or name on page {page}')
            fields = 'id name creatorName creatorType creatorTargetId favoriteCount itemCreatedUtc assetType'
            out.append(dict(at=at, position=len(out) + 1, **{k: row.get(k) for k in fields.split()}))
        if 'nextPageCursor' not in d:
            raise ValueError(f'Missing Marketplace pagination status on page {page}')
        cursor = d['nextPageCursor']
        if cursor is None:
            break
        if not isinstance(cursor, str) or not cursor.strip():
            raise ValueError(f'Invalid Marketplace cursor on page {page}')
        if cursor in cursors or (pages is None and ids in seen_pages):
            raise ValueError(f'Marketplace pagination loop on page {page}')
        seen_pages.add(ids)
        cursors.add(cursor)
    return dict(firstPage=CATALOG, hasMore=cursor is not None, pages=page, items=out)


def game_details(ids):
    """Refetch missing records once. Never join a partial batch as a complete scan."""
    ids = list(dict.fromkeys(_id(uid) for uid in ids))
    batches = []
    for start in range(0, len(ids), 50):
        pending = ids[start:start + 50]
        for attempt in range(2):
            if start or attempt:
                time.sleep(6.5)
            url = GAME_ENDPOINT + ','.join(pending)
            rows = get(url)['data']
            returned = {_id(row['id']) for row in rows}
            if len(returned) != len(rows) or not returned.issubset(pending):
                raise ValueError('Duplicate or unexpected game in batch ' + str(start))
            if rows:
                batches.append(dict(url=url, at=timestamp(), rows=rows))
            pending = [uid for uid in pending if uid not in returned]
            if not pending:
                break
        if pending:
            raise ValueError('Missing game details for ' + ','.join(pending))
    return batches


def join(batches, chart=None):
    rows = {}
    for batch in batches:
        for r in batch['rows']:
            uid = _id(r['id'])
            place = int(_id(r['rootPlaceId']))
            owner = r['creator']
            if (owner['type'] not in ('User', 'Group') or not isinstance(r['name'], str)
                    or not isinstance(r.get('description'), (str, type(None)))
                    or any(type(r[k]) is not int or r[k] < 0 for k in ('playing', 'visits'))):
                raise ValueError('Invalid game metadata for ' + uid)
            entry = dict(id=uid, place=place, name=r['name'], description=r.get('description'),
                       at=batch['at'], creator=owner['name'], owner=owner['type'] + ':' + _id(owner['id']),
                       playing=r['playing'], visits=r['visits'], created=r.get('created'), updated=r.get('updated'),
                       url='https://www.roblox.com/games/' + str(place))
            if chart is not None:
                if uid not in chart or chart[uid]['place'] != place:
                    raise ValueError('Place changed for ' + uid)
                entry.update(chart_title=chart[uid]['title'], chart_titles=chart[uid].get('titles', []),
                             ranks=chart[uid]['ranks'])
            if uid in rows:
                raise ValueError('Duplicate universe ' + uid)
            rows[uid] = entry
    if chart is not None and set(chart) != set(rows):
        raise ValueError('Missing chart metadata')
    return rows


def tokens(text):
    text = unicodedata.normalize('NFKC', text or '').casefold().replace('’', "'")
    return re.findall(r"[^\W_]+(?:'[^\W_]+)*", text)


def observed_terms(data):
    """Index each word and complete line. Any contiguous span remains searchable.

    Group source IDs by field, including names seen once, name changes and
    emote-only text. The original text and positions stay in discovery.json.
    """
    rows = {}

    def add(field, uid, text):
        for line in (text or '').splitlines():
            words = tokens(line)
            if words:
                for key in set(words) | {' '.join(words)}:
                    rows.setdefault(key, {}).setdefault(field, set()).add(_id(uid))

    for uid, row in data['games'].items():
        for name in {row.get('chart_title'), row['name'], *row.get('chart_titles', [])}:
            add('titles', uid, name)
        add('descriptions', uid, row.get('description'))
    for item in data['emotes']['items']:
        add('emotes', item['id'], item['name'])
    return {term: {field: sorted(ids) for field, ids in rows[term].items()} for term in sorted(rows)}


def compare(data):
    """The title summary is descriptive. The complete index drives searches."""
    games, market = data['games'], data['emotes']
    titles = defaultdict(set)
    for uid, row in games.items():
        for name in {row.get('chart_title'), row['name'], *row.get('chart_titles', [])}:
            for line in (name or '').splitlines():
                key = ' '.join(tokens(line))
                if key:
                    titles[key].add(uid)
    repeated = [dict(phrase=k, titles=sorted(ids)) for k, ids in sorted(titles.items()) if len(ids) > 1]
    return dict(chart_games=len(games), description_count=sum(bool(r.get('description')) for r in games.values()),
                emote_positions=len(market['items']), distinct_emotes=len({_id(i['id']) for i in market['items']}),
                marketplace_has_more=market.get('hasMore'), observed_terms=observed_terms(data),
                repeated_titles=repeated)


def references(data, results, terms):
    """Resolve all terms before issuing requests. Never trust a modified index."""
    index = observed_terms(data)
    if 'observed_terms' in results and index != results['observed_terms']:
        raise ValueError('Observed wording index disagrees with discovery.json')
    # Older snapshots lack observed_terms. Rebuild from the source in memory.
    requested = {}
    for term in terms:
        validate_term(term)
        phrase = ' '.join(tokens(term))
        requested[phrase] = {field: set() for field in ('titles', 'descriptions', 'emotes')}
    by_first = defaultdict(list)
    for phrase in requested:
        by_first[phrase.split()[0]].append(phrase)
    for line, sources in index.items():
        padded = ' ' + line + ' '
        for word in set(line.split()) & by_first.keys():
            for phrase in by_first[word]:
                if ' ' + phrase + ' ' in padded:
                    for field, ids in sources.items():
                        requested[phrase][field].update(ids)
    if not requested or not all(any(fields.values()) for fields in requested.values()):
        raise ValueError('Use observed wording from phrases.json for each --term')
    return {key: {field: sorted(ids) for field, ids in fields.items()} for key, fields in requested.items()}


def validate_term(term):
    if (not isinstance(term, str) or not tokens(term)
            or 'virlo_tkn_' in term.lower() or len(term.splitlines()) != 1):
        raise ValueError('Use a single public phrase')


def targeted(term):
    """Collect first-page search results in isolation. Quotes do not enforce a match."""
    validate_term(term)
    ids, pages = [], []
    for query in (term, '"' + term + '"'):
        params = dict(SearchQuery=query, SessionId=str(uuid.uuid4()))
        d = get(SEARCH_ENDPOINT + urllib.parse.urlencode(params))
        found = [_id(r['universeId']) for grp in d['searchResults'] if grp['contentGroupType'] == 'Game'
               for r in grp['contents'] if r.get('isSponsored') is False]
        pages.append(dict(query=query, ids=found))
        ids.extend(found)
        time.sleep(1)
    # A valid empty page is evidence of search coverage, not absence of a subject.
    return dict(term=term, pages=pages, games=join(game_details(list(dict.fromkeys(ids)))))


def matches(data):
    """Require complete words within a line, then keep title and body flags separate."""
    phrase = ' '.join(tokens(data['term']))
    if not phrase:
        raise ValueError('Empty search phrase')
    needle = ' ' + phrase + ' '

    def hit(s):
        return any(needle in ' ' + ' '.join(tokens(line)) + ' ' for line in (s or '').splitlines())

    rows = []
    for uid, row in data['games'].items():
        a, b = hit(row['name']), hit(row['description'])
        if a or b:
            rows.append(dict(id=uid, title=a, description=b, playing=row['playing'], url=row['url']))
    return sorted(rows, key=lambda r: -r['playing'])


def check_legacy_references(data, old, result):
    """Audit only the recorded sources. Old exports did not index all wording."""
    if any(old.get(key) != result[key] for key in
           ('chart_games', 'description_count', 'emote_positions', 'distinct_emotes')):
        raise ValueError('Mismatch in historical source counts')
    rows = old['shared'] + old['repeated_titles']
    rows += [dict(phrase=key, **value) for key, value in old['single_words'].items()]
    if rows:
        refs = references(data, old, [row['phrase'] for row in rows])
        for row in rows:
            expected = refs[row['phrase']]
            if any(ids != expected.get(k) for k, ids in row.items() if k != 'phrase'):
                raise ValueError('Mismatch in historical sources for ' + row['phrase'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--live', metavar='NEW_DIRECTORY', type=Path)
    mode.add_argument('--replay', metavar='DIRECTORY', type=Path)
    parser.add_argument('--pages', type=int, help='Explicit Marketplace page limit. Default follows every cursor.')
    parser.add_argument('--search', metavar='PHRASE', help='Separate targeted check instead of discovery')
    parser.add_argument('--observed', type=Path, help='Discovery directory supporting --search')
    a = parser.parse_args()
    if a.pages is not None and (a.pages < 1 or not a.live or a.search is not None):
        parser.error('Use a positive page limit only on live discovery.')
    if a.search is not None:
        if not a.live or not a.observed:
            parser.error('Provide --live and --observed DIRECTORY for a named search.')
        observed = {name: json.loads((a.observed / name).read_text(encoding='utf-8'))
                    for name in ('discovery.json', 'phrases.json')}
        sources = references(observed['discovery.json'], observed['phrases.json'], [a.search])
    elif a.observed:
        parser.error('Use --observed with --search.')
    if a.live:
        p = a.live
        p.mkdir(parents=True, exist_ok=False)
        if a.search:
            data = targeted(a.search)
            data['observed'] = sources
            write(p/'search.json', data)
            write(p/'matches.json', matches(data))
            print(len(matches(data)), 'matches in', len(data['games']), 'unique results')
        else:
            chart, receipts = index(charts())
            write(p/'chart-input.json', dict(receipts=receipts, index=chart))
            market = emotes(a.pages)
            write(p/'catalog-input.json', market)
            data = dict(charts=receipts, emotes=market, games=join(game_details(list(chart)), chart))
            write(p/'discovery.json', data)
            result = compare(data)
            write(p/'phrases.json', result)
            print(result['chart_games'], 'games,', result['distinct_emotes'], 'emotes,',
                  len(result['observed_terms']), 'observed words and lines.',
                  'More Marketplace pages available.' if market['hasMore'] else 'Marketplace exhausted.')
    else:
        def load(name):
            return json.loads((a.replay/name).read_text(encoding='utf-8'))
        checked = 0
        for source, target, fn in [('discovery.json', 'phrases.json', compare), ('search.json', 'matches.json', matches)]:
            if (a.replay/source).is_file():
                data, recorded = load(source), load(target)
                result = fn(data)
                if (target == 'phrases.json' and 'observed_terms' not in recorded
                        and {'shared', 'repeated_titles', 'single_words'} <= recorded.keys()):
                    check_legacy_references(data, recorded, result)
                    print('Checked historical source references only. Rebuilt the full index in memory.')
                elif result != recorded:
                    raise ValueError('Mismatch in ' + target)
                else:
                    print('Verified', target)
                checked += 1
        if not checked:
            raise ValueError('No complete snapshot found')


if __name__ == '__main__':
    main()
