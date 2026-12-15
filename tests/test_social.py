"""Synthetic responses only. No network, billing, or file writes."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
import unittest
from unittest.mock import call, patch

import social

NOW = datetime(2026, 10, 15, 12, tzinfo=timezone.utc)
CLIP = dict(platform="tiktok", author={"username": "test"}, views=200,
            publish_date="2026-10-14T10:00:00Z", is_paid=False,
            url="https://www.tiktok.com/@test/video/123?ref=ignored")


def page(*videos, **changes):
    data = dict(videos=list(videos), thin=True, applied=["tiktok"],
                not_applied=[], has_more=False)
    return {"data": dict(data, **changes)}


class SocialTests(unittest.TestCase):
    def setUp(self):
        self.reserve = patch("virlo_access.reserve", return_value=None).start()
        patch("virlo_access.from_keychain", return_value="").start()
        self.network = patch("social.http.client.HTTPSConnection").start()
        patch.dict("os.environ", {"VIRLO_API_KEY": "fake-secret"}).start()
        self.addCleanup(patch.stopall)

    def cli(self, *args, status=0):
        buf = StringIO()
        with redirect_stdout(buf):
            self.assertEqual(social.main(args), status)
        self.assertNotIn("fake-secret", buf.getvalue())
        return json.loads(buf.getvalue())

    def test_plan_is_offline_even_with_key(self):
        plan = self.cli("--formats", "--pages", "2")
        self.assertEqual(plan["mode"], "plan")
        self.assertEqual(plan["live_estimate_usd"], .55)
        self.assertEqual(set(plan["queries"]), {"tiktok", "youtube", "instagram"})
        self.assertEqual(self.cli("--platform", "youtube")["live_estimate_usd"], .05)
        self.cli("--live", "--pages", "0", status=2)
        self.cli("--live", "--pages", "41", status=2)
        self.network.assert_not_called()

    def test_key_and_explicit_live_required(self):
        with patch.dict("os.environ", {}, clear=True):
            self.cli("--live", status=2)
        self.network.assert_not_called()

    def test_redirect_rejected_without_following_or_printing_error(self):
        conn = self.network.return_value
        conn.getresponse.return_value.status = 302
        report = self.cli("--live", "--platform", "tiktok", status=1)
        self.assertIn("missing_or_failed_response", report["tiktok"]["flags"])
        self.network.assert_called_once_with("api.virlo.ai", timeout=25)
        self.assertEqual(conn.request.call_count, 1)
        conn.getresponse.return_value.read.assert_not_called()
        conn.close.assert_called_once_with()

    def test_input_offline_and_warnings_preserved(self):
        raw = page(CLIP, CLIP, dict(CLIP, is_paid=True, is_stitch=True),
                   dict(CLIP, views=None, publish_date=None, is_paid=None),
                   not_applied=["changed topic"])
        with patch("social.Path.read_text", return_value=json.dumps(raw)):
            result = self.cli("--platform", "tiktok", "--input", "fixture")
        self.network.assert_not_called()
        t = result["tiktok"]
        self.assertEqual(t["not_applied"], ["changed topic"])
        self.assertEqual(t["flags"], ["thin", "widened_filters"])
        one, two, three, four = t["videos"]
        self.assertEqual(one["url"], CLIP["url"].split("?")[0])
        self.assertIn("duplicate", two["flags"])
        self.assertIn("paid_or_suspected", three["flags"])
        self.assertIn("possible_repost_or_remix", three["flags"])
        self.assertIn("unknown_paid_status", four["flags"])
        self.assertIn("unknown_exact_time", four["flags"])
        self.assertIn("unknown_views", four["flags"])

    def test_dates_and_format_links(self):
        self.assertEqual(social.video(CLIP, "tiktok", NOW, set())["flags"], [])
        for shift in (-8, 1):
            item = dict(CLIP, publish_date=(NOW + timedelta(days=shift)).isoformat())
            self.assertIn("outside_week", social.video(item, "tiktok", NOW, set())["flags"])
        for name, link in (("instagram", "https://www.instagram.com/reel/xyz/"),
                           ("youtube", "https://youtube.com/shorts/12345678901")):
            item = dict(CLIP, platform=name, url=link)
            self.assertEqual(social.video(item, name, NOW, set())["flags"], [])
            item.update(url="https://example.com/watch?v=12345678901")
            self.assertIsNone(social.video(item, name, NOW, set())["url"])

    def test_cursor_only_and_budgeted(self):
        query = social.query("tiktok", NOW)
        self.assertEqual(query["posted_after"], "2026-10-08")
        self.assertEqual(query["topics"], ["Roblox"])
        self.assertEqual(query["content_types"], ["video"])
        self.assertEqual(query["sort"], "rising")
        replies = [page(CLIP, has_more=True, next_cursor=x) for x in ("one", "two")]
        with patch("social.request", side_effect=replies) as api:
            result = social.search("tiktok", NOW, 2, "key", None)
            self.assertEqual(api.call_args_list, [call("key", query), call("key", {"cursor": "one"})])
        self.assertIn("more_pages_available", result["flags"])

    def test_format_metadata_and_verified_fit(self):
        item = dict(id=12, name="Reveal", recipe="Reveal a result", lifecycle="rising",
                    creators_7d=23, creators_prev_7d=14,
                    examples=[dict(CLIP, verified_fit=True), dict(CLIP, verified_fit=False)])
        doc = dict(data=[item], pagination={"has_next_page": False},
                   meta={"updated_at": NOW.isoformat()})
        result = social.formats(doc, NOW)
        self.assertEqual(result["scope"], "global")
        self.assertFalse(result["flags"])
        trend = result["trends"][0]
        self.assertEqual((trend["creators_7d"], trend["creators_prev_7d"]), (23, 14))
        self.assertTrue(trend["examples"][0]["verified_fit"])
        self.assertIn("unverified_format_fit", trend["examples"][1]["flags"])
        result = social.formats(doc, NOW + timedelta(hours=4))
        self.assertIn("stale_or_unknown_refresh", result["flags"])

    def test_provider_errors_and_key_are_never_printed(self):
        with patch("social.request", side_effect=OSError("fake-secret")):
            self.cli("--live", "--platform", "tiktok", status=1)
        with patch("social.request", return_value=page(dict(CLIP, author={"username": "fake-secret"}))):
            self.cli("--live", "--platform", "tiktok", status=2)

    def test_partial_bundle_is_explicit(self):
        bundle = {"tiktok": page(), "formats": {"data": []}}
        with patch("social.Path.read_text", return_value=json.dumps(bundle)):
            result = self.cli("--input", "fixture", "--formats", status=1)
        self.assertIn("no_results", result["formats"]["flags"])
        self.assertIn("missing_or_failed_response", result["youtube"]["flags"])
        self.assertIn("no_results", result["tiktok"]["flags"])
        self.network.assert_not_called()
