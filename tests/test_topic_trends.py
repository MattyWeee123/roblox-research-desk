"""Synthetic tests only. No network or provider fees."""
from contextlib import redirect_stderr, redirect_stdout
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

    def test_today_prefers_local_date_and_flags_fallback(self):
        # At 08:00 Eastern the daily job may still be serving yesterday's list.
        doc = envelope(item(), day="2026-11-14")
        doc["data"][0]["title"] = "Topic Trends for Nov 15"
        with patch("topic_trends.fetch", return_value=doc) as fetch:
            report = self.cli("--today", "--live")
        self.reserve.assert_called_once_with("classified", "topics", 25)
        fetch.assert_called_once()
        self.assertEqual(urlsplit(fetch.call_args.args[1]).path, "/v1/topic-trends/today")
        self.assertIn("older_daily_list", report["flags"])
        self.assertEqual(report["missing_local_dates"], [TODAY])
        self.assertIn("historical_reading", report["topics"][0]["flags"])
        self.assertEqual(report["topics"][0]["local_date"], "2026-11-14")
        self.assertEqual(topics.digest([doc], "global", [TODAY], NOW)["topics"], [])
        self.assertEqual(topics.lists("global", NOW.replace(hour=12), True)[0], [TODAY])
        summer = datetime(2026, 7, 15, 11, tzinfo=timezone.utc)
        self.assertEqual(topics.lists("global", summer, True)[0], ["2026-07-15"])

    def test_format_plan_never_spends_and_invalid_cues_fail_before_access(self):
        result = self.cli("--check-format", "night reveal | light swap")
        self.assertEqual(result["live_estimate_usd"], .15)
        self.assertEqual(set(result["queries"]), {"tiktok", "youtube", "instagram"})
        for platform, body in result["queries"].items():
            self.assertEqual(body["platforms"], [platform])
            self.assertEqual(body["topics"], ["Roblox", "night reveal|light swap"])
            self.assertEqual(body["content_types"], ["video"])
            self.assertEqual(body["posted_after"], "2026-11-08")
        for args in ([""], [" |x"], ["x|"], ["x|Roblox"], ["x", "--region", "us"],
                     ["x", "--check", "topic"], ["x", "--today"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                topics.main(["--live", "--check-format", *args])
        self.reserve.assert_not_called()
        self.network.assert_not_called()

    def test_format_search_one_reservation_three_first_pages(self):
        def response(key, body):
            p = body["platforms"][0]
            return {"data": dict(videos=[], thin=True, has_more=True, next_cursor="not-used",
                                 applied=[p, "from 2026-11-08", "about: Roblox + night reveal/light swap"],
                                 not_applied=[])}
        with patch("social.request", side_effect=response) as request:
            result = self.cli("--check-format", "night reveal|light swap", "--live")
        self.reserve.assert_called_once_with("classified", "subject", 15)
        self.assertEqual(request.call_count, 3)
        for platform, call in zip(result["queries"], request.call_args_list):
            self.assertEqual(call.args[1], result["queries"][platform])
            self.assertEqual(result[platform]["filter_status"], "exact")
            self.assertIn("no_results", result[platform]["flags"])
        self.assertEqual(result["status"], "discovery_only")

    def test_format_rejects_relaxed_or_unverifiable_receipts(self):
        labels = ["tiktok", "from 2026-11-08"]
        body = dict(topics.social.query("tiktok", NOW), topics=["Roblox", "night reveal"])
        about = "about: roblox + night reveal"
        for applied, rejected, expected in [
            (labels + [about], [], "exact"),
            (labels + ["about: roblox", "about: Night Reveal"], [], "exact"),
            (labels + ["about: roblox"], ["about: night reveal (widened)"], "widened"),
            (labels + ["about: roblox", "prefer: Night Reveal"], [], "unverifiable"),
            (labels + ["about: roblox/night reveal"], [], "unverifiable"),
            (labels + ["about: roblox + night reveal tutorial"], [], "unverifiable"),
            (labels + ["about: night reveal"], [], "unverifiable"),
            (["instagram", "from 2026-11-08", about], [], "unverifiable"),
            (["tiktok", "from 2026-10-08", about], [], "unverifiable"),
            (labels + [about], None, "unverifiable"),
            (None, [], "unverifiable"),
        ]:
            with self.subTest(applied=applied, rejected=rejected):
                doc = dict(data=dict(videos=[VIDEO], thin=True, has_more=False,
                                     applied=applied, not_applied=rejected))
                result = topics.check("tiktok", NOW, doc, body)
                self.assertEqual(result["filter_status"], expected)
                self.assertEqual("format_filter_not_confirmed" in result["flags"], expected != "exact")
                self.assertEqual(result["videos"][0]["url"], VIDEO["url"])

    def test_format_search_stops_after_error_and_preserves_offline_gaps(self):
        with patch("social.request", side_effect=OSError("classified")) as search:
            result = self.cli("--check-format", "cue", "--live", status=1)
        search.assert_called_once()
        self.assertIn("not_requested_after_error", result["youtube"]["flags"])
        self.assertEqual(result["youtube"]["filter_status"], "unverifiable")
        with patch("topic_trends.Path.read_text", return_value='{}'):
            offline = self.cli("--check-format", "cue", "--input", "fixture", status=1)
        self.assertEqual(offline["tiktok"]["filter_status"], "unverifiable")
        self.reserve.assert_called_once()
        self.network.assert_not_called()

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
