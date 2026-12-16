"""Read one free week of Statroblox player history on demand.

The daily figure is a mean of reported concurrent-player samples. It does
not measure daily unique players, plays, search volume or interest in a phrase.
"""
from datetime import datetime, timedelta, timezone
import http.client
import json
import math
import re
from statistics import mean

SOURCE = "https://statroblox.com/ai"
ENDPOINT = "https://statroblox.com/mcp"
TOOL = "get_roblox_player_history"
UTC = timezone.utc


def _id(value):
    if type(value) not in (str, int) or not re.fullmatch(r"[1-9][0-9]{0,18}", str(value)):
        raise ValueError("Expected a positive Roblox universe ID")
    return int(value)


def _fetch(uid):
    request = dict(jsonrpc="2.0", id=1, method="tools/call",
                   params=dict(name=TOOL, arguments=dict(universeId=uid, range="1w")))
    conn = http.client.HTTPSConnection("statroblox.com", timeout=15)
    try:
        conn.request("POST", "/mcp", body=json.dumps(request),
                     headers={"Content-Type": "application/json",
                              "Accept": "application/json, text/event-stream"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"Statroblox HTTP {response.status}")
        message = json.loads(response.read(1_000_000))
    finally:
        conn.close()
    result = message.get("result", {})
    if (message.get("id") != 1 or message.get("error") or result.get("isError")
            or not result.get("content") or result["content"][0].get("type") != "text"):
        raise ValueError("Statroblox tool response unavailable")
    return json.loads(result["content"][0]["text"])


def _empty(uid, observed):
    if observed.tzinfo is None:
        raise ValueError("Observation time must have a time zone")
    observed = observed.astimezone(UTC)
    days = [(observed.date() - timedelta(days=i)).isoformat() for i in range(7, 0, -1)]
    return dict(universe_id=uid, source=SOURCE, endpoint=ENDPOINT, tool=TOOL, range="1w",
                observed_utc=observed.isoformat(), metric="mean sampled concurrent players (CCU)",
                status="unavailable", points=[], daily=dict.fromkeys(days),
                sample_counts=dict.fromkeys(days), interval_hours=None, error=None)


def summarize(universe_id, data, observed):
    """Reproduce a receipt using the observation time and unwrapped MCP result."""
    uid = _id(universe_id)
    receipt = _empty(uid, observed)
    if data.get("range") != "1w" or not isinstance(data.get("points"), list):
        raise ValueError("Expected one week of player history")
    readings = {}
    for row in data["points"]:
        stamp = datetime.fromisoformat(row["time"].replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("Missing time zone")
        stamp = stamp.astimezone(UTC)
        value = row["playing"]
        if (stamp > observed or stamp in readings or type(value) not in (int, float)
                or not math.isfinite(value) or value < 0):
            raise ValueError("Invalid player history point")
        readings[stamp] = value

    times = sorted(readings)
    by_date = {day: [] for day in receipt["daily"]}
    for stamp in times:
        value = readings[stamp]
        receipt["points"].append(dict(time=stamp.isoformat().replace("+00:00", "Z"), playing=value))
        day = stamp.date().isoformat()
        if day in by_date:
            by_date[day].append((stamp, value))
    receipt["sample_counts"] = {day: len(rows) for day, rows in by_date.items()}
    if not times:
        receipt["error"] = "No player history returned"
        return receipt

    # The service returned hourly samples for some games and two-hour
    # samples for others. The two-hour clock can start on either parity.
    # Infer one clock for the whole response so a day with missing hourly
    # readings cannot silently qualify as a fully sampled two-hour day.
    gaps = {b - a for a, b in zip(times, times[1:])}
    interval = None
    if all(not (t.minute or t.second or t.microsecond) for t in times):
        if timedelta(hours=1) in gaps:
            interval = 1
        elif timedelta(hours=2) in gaps and len({t.hour % 2 for t in times}) == 1:
            interval = 2
    receipt["interval_hours"] = interval
    receipt["status"] = "partial"
    if interval is None:
        receipt["error"] = "Unknown sampling interval"
        return receipt
    expected = list(range(times[0].hour % interval, 24, interval))
    for day, rows in by_date.items():
        if [t.hour for t, _ in rows] == expected:
            receipt["daily"][day] = mean(v for _, v in rows)
    if all(v is not None for v in receipt["daily"].values()):
        receipt["status"] = "complete"
    elif all(v is None for v in receipt["daily"].values()):
        receipt["error"] = "No fully sampled UTC day"
    return receipt


def history(universe_id):
    """One anonymous read. Missing days remain null and never imply zero players."""
    uid = _id(universe_id)
    try:
        return summarize(uid, _fetch(uid), datetime.now(UTC))
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError,
            AttributeError, IndexError, OverflowError) as exc:
        # Do not persist untrusted error text or incomplete responses.
        receipt = _empty(uid, datetime.now(UTC))
        code = re.fullmatch(r"Statroblox HTTP [0-9]{3}", str(exc))
        receipt["error"] = code[0] if code else f"Player history unavailable ({type(exc).__name__})"
        return receipt


def compare_weeks(place_id, response, observed):
    """Require two aligned sets of 168 hourly means from one source on one place."""
    place = _id(place_id)
    data = response["data"]
    if (str(data.get("place_id")) != str(place) or data.get("resolution") != "hour"
            or observed.tzinfo is None or not isinstance(data.get("points"), list)):
        raise ValueError("Wrong place, time zone or resolution")
    end = observed.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - timedelta(days=14)
    values = [None] * 336
    for point in data["points"]:
        t = datetime.fromisoformat(point["t"].replace("Z", "+00:00"))
        if t.tzinfo is None:
            raise ValueError("Unknown time zone")
        if not start <= t < end:
            continue
        hour = int((t-start).total_seconds() // 3600)
        value = point["players"]
        if (t != start + timedelta(hours=hour) or values[hour] is not None
                or type(value) not in (int, float) or not math.isfinite(value) or value < 0):
            raise ValueError("Invalid hourly sample")
        values[hour] = value
    weeks = [values[:168], values[168:]]
    prior, current = [mean(w) if None not in w else None for w in weeks]
    return dict(source=f"https://ccucheck.com/games/{place}", place_id=place,
                first_day=str(start.date()), last_day=str((end-timedelta(days=1)).date()),
                observed=observed.isoformat(), hourly_means=values,
                hours_present=[168-w.count(None) for w in weeks],
                previous_mean=prior, current_mean=current,
                change_pct=100*(current/prior-1) if prior and current is not None else None)


def weekly_activity(place_id, observed):
    """Public game activity only. No identity, login, or social growth inference."""
    place = _id(place_id)
    conn = http.client.HTTPSConnection("ccucheck.com", timeout=12)
    try:
        conn.request("GET", f"/api/v1/games/{place}/history?days=16&resolution=hour",
                     headers={"Accept": "application/json"})
        reply = conn.getresponse()
        if reply.status != 200:
            return dict(place_id=place, change_pct=None, error=f"CCUCheck HTTP {reply.status}")
        return compare_weeks(place, json.loads(reply.read(1_000_000)), observed)
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError, http.client.HTTPException):
        return dict(place_id=place, change_pct=None, error="Missing or invalid CCUCheck data")
    finally:
        conn.close()
