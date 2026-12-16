"""Offline response and UTC coverage tests for the free player-history client."""
from datetime import datetime, timedelta, timezone
import json
from unittest import TestCase
from unittest.mock import patch

import activity

UTC = timezone.utc
NOW = datetime(2026, 12, 16, 4, tzinfo=UTC)
START = datetime(2026, 12, 9, tzinfo=UTC)


def point(hour, playing=0):
    return dict(time=(START + timedelta(hours=hour)).isoformat(), playing=playing)


def sample(rows):
    return activity.summarize("71", dict(range="1w", points=rows), NOW)


def envelope(rows):
    return dict(jsonrpc="2.0", id=1, result=dict(content=[
        dict(type="text", text=json.dumps(dict(range="1w", points=rows)))
    ]))


class ActivityTests(TestCase):
    def test_even_and_odd_two_hour_clocks(self):
        for phase in (0, 1):
            rows = [point(h, h) for h in range(phase, 24*7+2, 2)]
            result = sample(rows[::-1])
            self.assertEqual(result["status"], "complete")
            self.assertEqual(result["interval_hours"], 2)
            self.assertEqual(list(result["daily"].values()), [day*24+11+phase for day in range(7)])
            self.assertEqual(set(result["sample_counts"].values()), {12})
            self.assertNotIn("2026-12-16", result["daily"])
            self.assertEqual(len(result["points"]), 85)

    def test_hourly_partial_day_and_true_zeros(self):
        rows = [point(h) for h in range(8, 72)]
        # Hourly samples missing every other point on a later date.
        rows.extend(point(h, 3.5) for h in range(72, 96, 2))
        result = sample(rows)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["interval_hours"], 1)
        self.assertEqual(list(result["sample_counts"].values()), [16, 24, 24, 12, 0, 0, 0])
        self.assertEqual(list(result["daily"].values()), [None, 0, 0, None, None, None, None])

    def test_sparse_or_uncovered(self):
        for hours in ([0, 1, 12, 14], [1, 4, 9], [1], [0, 3, 5], [h+0.5 for h in range(24)]):
            result = sample([point(h, 4) for h in hours])
            self.assertEqual(result["status"], "partial")
            self.assertTrue(result["error"])
            self.assertEqual(list(result["daily"].values()), [None]*7)
        self.assertEqual(sample([])["status"], "unavailable")

    def test_utc_calendar_and_fractional_means(self):
        rows = [point(h, 2.5) for h in range(1, 24)]
        rows.append(dict(time="2026-12-08T19:00:00-05:00", playing=14.5))
        result = sample(rows)
        self.assertEqual(result["daily"]["2026-12-09"], 3)
        self.assertEqual(result["points"][0]["time"], "2026-12-09T00:00:00Z")

    def test_invalid_data(self):
        for rows in ([point(1), point(1)], [point(250)], [point(0, True)], [point(0, -1)],
                     [point(1, float("nan"))], [point(1, float("inf"))],
                     [dict(time="2026-12-11T00:00:00", playing=5)]):
            with self.assertRaises(ValueError):
                sample(rows)
        with self.assertRaises(ValueError):
            activity.summarize(71, {"range":"1m", "points":[]}, NOW)

    @patch("activity.http.client.HTTPSConnection")
    def test_only_one_public_one_week_request(self, connection):
        conn = connection.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps(envelope([])).encode()
        result = activity.history("71")
        self.assertEqual(result["universe_id"], 71)
        self.assertEqual(result["source"], "https://statroblox.com/ai")
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(list(result["sample_counts"].values()), [0]*7)
        json.dumps(result, allow_nan=False)
        connection.assert_called_once_with("statroblox.com", timeout=15)
        conn.request.assert_called_once()
        args, kwargs = conn.request.call_args
        self.assertEqual(args, ("POST", "/mcp"))
        self.assertEqual(set(kwargs["headers"]), {"Content-Type", "Accept"})
        self.assertEqual(json.loads(kwargs["body"])["params"],
                         dict(name="get_roblox_player_history", arguments=dict(universeId=71, range="1w")))
        conn.close.assert_called_once()

    @patch("activity.http.client.HTTPSConnection")
    def test_failure_no_retry_or_error_echo(self, connection):
        conn = connection.return_value
        response = conn.getresponse.return_value
        response.status = 429
        result = activity.history(71)
        conn.request.assert_called_once()
        conn.close.assert_called_once()
        self.assertEqual(result["error"], "Statroblox HTTP 429")
        self.assertEqual(list(result["sample_counts"].values()), [None]*7)
        response.status = 200
        for raw in (b'{"id":1,"result":{"isError":true,"message":"unsafe"}}',
                    json.dumps(envelope([point(0, "unsafe")])).encode(), b"unsafe"):
            response.read.return_value = raw
            result = activity.history(71)
            self.assertEqual(result["status"], "unavailable")
            self.assertNotIn("unsafe", json.dumps(result))

    @patch("activity._fetch")
    def test_reject_invalid_id_without_network(self, fetch):
        for value in (None, 0, True, -1, 1.5, "0", "1/2", "12\n", "https://example.com"):
            with self.assertRaises(ValueError):
                activity.history(value)
        fetch.assert_not_called()


class WeeklyComparisonTests(TestCase):
    def setUp(self):
        start = START - timedelta(days=7)
        self.points = [dict(t=(start+timedelta(hours=i)).isoformat(), players=10 if i<168 else 8)
                       for i in range(337)]
        self.response = dict(data=dict(place_id="55", resolution="hour", points=self.points))

    def test_two_complete_periods_exclude_partial_today(self):
        a = activity.compare_weeks(55, self.response, NOW)
        self.assertEqual((a["first_day"], a["last_day"]), ("2026-12-02", "2026-12-15"))
        self.assertEqual(a["hours_present"], [168,168])
        self.assertAlmostEqual(a["change_pct"], -20)
        self.points.pop(16)
        b = activity.compare_weeks(55, self.response, NOW)
        self.assertEqual(b["hours_present"], [167,168])
        self.assertIsNone(b["change_pct"])

    def test_zero_base_duplicates_and_wrong_game(self):
        for row in self.points[:168]:
            row["players"] = 0
        self.assertIsNone(activity.compare_weeks(55,self.response,NOW)["change_pct"])
        with self.assertRaises(ValueError):
            activity.compare_weeks(56,self.response,NOW)
        self.points.append(self.points[0])
        with self.assertRaises(ValueError):
            activity.compare_weeks(55,self.response,NOW)

    @patch("activity.http.client.HTTPSConnection")
    def test_no_imputed_missing_game_data(self, connection):
        reply = connection.return_value.getresponse.return_value
        reply.status = 404
        self.assertIsNone(activity.weekly_activity(55, NOW)["change_pct"])
        reply.status = 200
        reply.read.return_value = json.dumps(self.response).encode()
        self.assertAlmostEqual(activity.weekly_activity(55, NOW)["change_pct"], -20)
