"""Synthetic tests only. No network or provider fees."""
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import topic_trends as topics


NOW = datetime(2026, 11, 15, 13, tzinfo=timezone.utc)
TODAY = "2026-11-15"
VIDEO = dict(platform="tiktok", url="https://www.tiktok.com/@test/video/123",
             views=800, publish_date="2026-11-15T09:00:00Z", author={"username": "test"},
             is_paid=False, intelligence={"primary_topic": "Example subject"})


def item(**changes):
    return dict(dict(trend={"id": "s", "name": "Example subject", "category": "memes"},
                     trend_group_id="d", detected_at="2026-11-14T13:00:00Z",
                     momentum={"status": "rising", "views_per_hour": 1234,
                               "updated_at": "2026-11-15T12:55:00Z"},
                     top_exemplars=[VIDEO]), **changes)


def envelope(*items, day=TODAY):
    return {"data": [dict(id="d", region="global", local_date=day, trends=list(items))]}


class TopicTests(unittest.TestCase):
    def setUp(self):
        self.reserve = patch("virlo_access.reserve", return_value=None).start()
        patch("virlo_access.from_keychain", return_value="").start()
        self.network = patch("http.client.HTTPSConnection").start()
        patch("topic_trends.datetime").start().now.return_value = NOW
        patch.dict("os.environ", {"VIRLO_API_KEY": "classified"}).start()
        self.addCleanup(patch.stopall)

    def cli(self, *args, status=0):
        text = StringIO()
        with redirect_stdout(text):
            self.assertEqual(topics.main(args), status)
        self.assertNotIn("classified", text.getvalue())
        return json.loads(text.getvalue())

    def test_default_plans_no_network(self):
        self.assertEqual(self.cli()["live_estimate_usd"], .50)
        self.assertEqual(self.cli("--today")["live_estimate_usd"], .25)
        result = self.cli("--check", "example")
        self.assertEqual(result["live_estimate_usd"], .15)
        self.assertEqual(set(result["queries"]), {"youtube", "instagram", "tiktok"})
        for platform, body in result["queries"].items():
            self.assertEqual(body["platforms"], [platform])
            self.assertEqual(body["topics"], ["Roblox", "example"])
        self.network.assert_not_called()

    def test_local_windows_and_two_call_limit(self):
        dates, paths = topics.lists("global", NOW, False)
        self.assertEqual(len(dates), 7)
        self.assertEqual(len(paths), 2)
        latest, prior = [parse_qs(urlsplit(path).query) for path in paths]
        self.assertEqual(latest["start_date"], prior["end_date"])
        self.assertEqual(prior["start_date"], ["2026-11-09"])
        self.assertEqual(latest["end_date"], ["2026-11-16"])
        self.assertNotIn("category", latest)
        self.assertEqual(latest["limit"], ["100"])
        self.assertIn("start_date=2026-11-11", topics.lists("sg", NOW, False)[1][0])
        self.assertEqual(topics.lists("global", NOW.replace(hour=11), True)[0], ["2026-11-14"])

    def test_offline_import_stays_offline(self):
        with patch("topic_trends.Path.read_text", return_value=json.dumps(envelope(item()))):
            result = self.cli("--input", "fixture")
        self.assertEqual(result["topics"][0]["name"], "Example subject")
        self.assertIn("missing_daily_lists", result["flags"])
        self.network.assert_not_called()

    def test_momentum_and_filler(self):
        doc = envelope(item(), item())
        result = topics.digest([doc], "global", [TODAY], NOW)
        self.assertEqual(result["flags"], ["duplicate_removed"])
        row, = result["topics"]
        self.assertEqual(row["flags"], [])
        self.assertEqual(row["examples"][0]["url"], VIDEO["url"])
        self.assertEqual(row["views_per_hour"], 1234)
        doc = envelope(item(momentum=None, trend_group_id="older"), day="2026-11-14")
        out_of_window = topics.digest([doc], "global", [TODAY], NOW)
        self.assertEqual(out_of_window["topics"], [])
        self.assertIn("outside_requested_dates", out_of_window["flags"])
        row = topics.digest([doc], "global", [TODAY, "2026-11-14"], NOW)["topics"][0]
        self.assertIsNone(row["views_per_hour"])
        self.assertIn("earlier_list_filler", row["flags"])
        self.assertIn("unmeasured_momentum", row["flags"])
        self.assertIn("historical_reading", row["flags"])

    def test_empty_and_capped_lists(self):
        result = topics.digest([{"data": []}], "global", [TODAY], NOW)
        self.assertIn("no_topics", result["flags"])
        result = topics.digest([envelope(*[item()] * 100)], "global", [TODAY], NOW)
        self.assertIn("possible_truncation", result["flags"])

    def test_check_preserves_filter_warnings(self):
        doc = dict(data=dict(videos=[VIDEO], thin=True, not_applied=["topic widened"],
                             applied=["tiktok"], has_more=True))
        result = topics.check("tiktok", NOW, doc)
        self.assertEqual(result["videos"][0]["primary_topic"], "Example subject")
        self.assertIn("widened_filters", result["flags"])
        self.assertIn("more_pages_available", result["flags"])

    def test_partial_search_retains_receipts_and_stops_new_charges(self):
        doc = dict(data=dict(videos=[VIDEO], thin=False, not_applied=[],
                             applied=["tiktok"], has_more=False))
        with patch("topic_trends.Path.read_text", return_value=json.dumps({"tiktok": doc})):
            offline = self.cli("--check", "example", "--input", "fixture", status=1)
            self.assertEqual(offline["status"], "incomplete")
            self.assertIn("missing_or_failed_response", offline["instagram"]["flags"])
            self.assertEqual(offline["tiktok"]["videos"][0]["url"], VIDEO["url"])
        with patch("social.request", side_effect=[doc, OSError("classified")]) as request:
            live = self.cli("--check", "example", "--live", status=1)
            self.assertEqual(request.call_count, 2)
            self.assertIn("not_requested_after_error", live["youtube"]["flags"])
            self.assertEqual(live["tiktok"]["videos"], offline["tiktok"]["videos"])

    def test_key_redirect_and_error_safety(self):
        with patch.dict("os.environ", {}, clear=True):
            self.cli("--live", status=2)
        self.network.assert_not_called()
        conn = self.network.return_value
        conn.getresponse.return_value.status = 302
        self.cli("--live", status=1)
        self.network.assert_called_once_with("api.virlo.ai", timeout=25)
        self.assertEqual(conn.request.call_count, 1)
        conn.getresponse.return_value.read.assert_not_called()
        conn.close.assert_called_once()
        with patch("topic_trends.fetch", side_effect=OSError("classified")):
            self.cli("--live", status=1)
        with patch("topic_trends.fetch", return_value=envelope(item(trend={"name": "classified"}))):
            self.cli("--today", "--live", status=2)


if __name__ == "__main__":
    unittest.main()
