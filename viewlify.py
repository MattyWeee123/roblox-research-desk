"""Anonymous Viewlify MCP preview. No API key or retry. Discovery leads only.
https://github.com/benjaminb10/viewlify-mcp · https://viewlify.app/tiktok-data-api
"""
from datetime import datetime, timedelta, timezone
import http.client
import json
import re

CATEGORIES = (None, "gaming", "food", "fitness", "beauty", "pets", "comedy", "sports", "music")
# Call numbers from the previous preview CSV. Exclude retry, unrouted and non-trending calls.
REPLAY_CALLS = dict(zip(("5", "3", "6", "7", "8", "9", "10", "13", "14"), CATEGORIES))
VIDEO = re.compile(r"https://(?:www\.)?tiktok\.com/@([A-Za-z0-9_.-]+)/video/([0-9]+)/?")


def _rpc(headers, method, params, number=None):
    request = dict(jsonrpc="2.0", method=method, params=params)
    if number is not None:
        request["id"] = number
    conn = http.client.HTTPSConnection("viewlify.app", timeout=15)
    try:
        conn.request("POST", "/api/mcp", json.dumps(request), headers)
        response = conn.getresponse()
        if response.status == 429:
            raise ValueError("Viewlify preview rate limit reached")
        if not 200 <= response.status < 300:
            raise ValueError(f"Viewlify HTTP {response.status}")
        if response.getheader("Mcp-Session-Id"):
            headers["Mcp-Session-Id"] = response.getheader("Mcp-Session-Id")
        if number is None:
            return
        reply = json.loads(response.read(1_000_000))
        result = reply.get("result") if isinstance(reply, dict) else None
        if (not isinstance(result, dict) or reply.get("id") != number
                or reply.get("error") or result.get("isError")):
            raise ValueError("Viewlify MCP error or preview limit reached")
        return result
    except http.client.HTTPException as exc:
        raise ValueError("Viewlify transport failure") from exc
    finally:
        conn.close()


def _previews():
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    init = _rpc(headers, "initialize", dict(protocolVersion="2025-06-18", capabilities={},
                 clientInfo=dict(name="ResearchDesk", version="1.0")), 1)
    headers["MCP-Protocol-Version"] = init["protocolVersion"]
    _rpc(headers, "notifications/initialized", {})
    for number, category in enumerate(CATEGORIES, 2):
        args = {"category": category} if category else {}
        result = _rpc(headers, "tools/call", dict(name="get_trending", arguments=args), number)
        page = json.loads(result["content"][0]["text"])
        if (page.get("showcase") is not True or page.get("category") != category
                or not isinstance(page.get("videos"), list) or len(page["videos"]) > 5):
            raise ValueError("Unexpected Viewlify preview or category")
        for row in page["videos"]:
            yield category, row


def _normalize(now, rows, basis):
    end = now.astimezone(timezone.utc).date()
    by_id = {}
    for category, row in rows:
        match = VIDEO.fullmatch(str(row.get("url")))
        views = row.get("views")
        if not match or type(views) is not int or views < 0:
            continue
        creator, ident = match.groups()
        if str(row.get("handle", creator)).lstrip("@").casefold() != creator.casefold():
            continue
        try:
            stamp = datetime.fromisoformat(str(row.get("publishedAt")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if stamp.tzinfo is None:
            continue
        day = stamp.astimezone(timezone.utc).date()
        if not end - timedelta(days=7) <= day < end:
            continue
        if ident not in by_id:
            by_id[ident] = dict(platform="tiktok", url=f"https://www.tiktok.com/@{creator}/video/{ident}",
                                creator=creator, title=str(row.get("title") or ""), views=views,
                                date=day.isoformat(), categories=[], title_basis=basis)
        labels = by_id[ident]["categories"]
        if (category or "general") not in labels:
            labels.append(category or "general")
    return list(by_id.values())


def collect(now):
    """Nine free get_trending calls. Stop on the first failure."""
    try:
        return _normalize(now, _previews(), "preview")
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError("Unexpected Viewlify MCP response") from exc


def replay(now, csv_rows):
    """Pure replay of saved preview-sources.csv rows from csv.DictReader."""
    rows = ((REPLAY_CALLS[call], dict(url=r["source"], title=r["caption_hint"],
             views=int(r["views_snapshot"]), publishedAt=r["post_date_utc"] + "T00:00:00Z"))
            for r in csv_rows for call in r["call_ids"].split() if call in REPLAY_CALLS)
    return _normalize(now, rows, "caption_hint")
