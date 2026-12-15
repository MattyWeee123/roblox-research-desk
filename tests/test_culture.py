"""Offline checks for the manual discovery adapter."""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timezone
from io import StringIO
import json
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import culture


NOW = datetime(2026, 1, 2, 12, tzinfo=timezone.utc)


class CultureTests(TestCase):
    def test_no_implicit_spend_or_keyword(self):
        with patch("culture.request") as paid, patch("culture.virlo_access.credential") as cred:
            out = StringIO()
            with redirect_stdout(out):
                self.assertEqual(culture.main([]), 0)
                self.assertEqual(culture.main(["--compare-tag", "example"]), 0)
                self.assertEqual(culture.main(["--lookup", "tiktok", "search", "two words"]), 0)
            paid.assert_not_called()
            cred.assert_not_called()
        doc = json.loads(out.getvalue().splitlines()[0])
        self.assertEqual(doc["credits"], 45)
        self.assertEqual(len(doc["requests"]), 9)
        self.assertNotIn("roblox", str(doc).lower())

    def test_window_and_coverage(self):
        plan = list(culture.discovery(NOW))
        for i, platform in enumerate(culture.PLATFORMS):
            recent, past, search = plan[3*i:3*i+3]
            for item, a, b in ((recent,"2025-12-26","2026-01-01"),(past,"2025-12-19","2025-12-25")):
                params = parse_qs(urlsplit(item[2]).query)
                self.assertEqual(params["start_date"], [a])
                self.assertEqual(params["end_date"], [b])
                self.assertEqual(params["limit"], ["100"])
            self.assertEqual(search[3]["platforms"], [platform])
            self.assertNotIn("topics", search[3])

    def test_unknown_growth_and_missing_charts(self):
        def fetch(url, body):
            if body:
                return {"data":{"videos":[], "not_applied":["geography"], "has_more": True}}
            if "/youtube/" in url:
                raise OSError("offline")
            old = "2025-12-19" in url
            rows = [dict(hashtag="#Tea",count=8 if old else 10,total_views=345)]
            if not old:
                rows.append(dict(hashtag="new",count=8))
            return {"data":rows}
        result = culture.scan(NOW, fetch)
        self.assertEqual(len(result["errors"]), 2)
        obs = result["platforms"]["tiktok"]
        self.assertEqual(obs["chart"][0]["post_growth_pct"], 25)
        self.assertIsNone(obs["chart"][1]["post_growth_pct"])
        self.assertEqual(obs["videos"]["relaxed"], ["geography"])
        self.assertTrue(obs["videos"]["more"])
        self.assertFalse(result["platforms"]["youtube"]["chart"])

    def test_check_specific_tag(self):
        for n, expected in [(8,25),(0,None)]:
            def f(url):
                return {"data":{"hashtag":"tea","video_count":n if "2025-12-19" in url else 10}}
            result = culture.performance("#Tea", NOW, f)
            self.assertEqual(result.get("post_growth_pct"), expected)
            self.assertEqual(len(result["queries"]), 2)
        failed = culture.performance("tea", NOW, lambda u: {"data":{"hashtag":"other","video_count":12}})
        self.assertEqual(len(failed["errors"]), 2)
        self.assertNotIn("post_growth_pct", failed)

    def test_raw_lookup_safety(self):
        self.assertEqual(culture.lookup("youtube", "search", "a & b"),
                         "/v1/raw/youtube/search?q=a+%26+b")
        for cmd in (["--live","fake","--step","3"], ["--live","fake","--lookup","youtube","search","x"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                culture.main(cmd)
        with self.assertRaises(ValueError):
            culture.lookup("instagram","transcript","abc")
        with self.assertRaises(ValueError):
            culture.lookup("tiktok","detail","id&secret")
        with self.assertRaises(ValueError):
            culture.performance("../admin",NOW)

    def test_reject_inactive_runs_before_key_access(self):
        run = dict(finished=True, date="2026-01-02", workflow="manual-culture-v6")
        with patch("culture.tracker.read",return_value=run), patch("culture.virlo_access.credential") as key:
            with self.assertRaises(ValueError):
                culture.live_key("demo","culture",45)
            key.assert_not_called()

    def test_rss_dates(self):
        xml = """<rss xmlns:ht="https://trends.google.com/trending/rss"><channel>
        <item><title>fresh</title><pubDate>Thu, 01 Jan 2026 13:00:00 +0000</pubDate>
        <ht:approx_traffic>500+</ht:approx_traffic></item>
        <item><title>old</title><pubDate>Thu, 01 Jan 2025 13:00:00 +0000</pubDate></item>
        </channel></rss>"""
        records = culture.searches(xml,NOW)
        self.assertEqual(len(records),1)
        self.assertEqual(records[0]["traffic"],"500+")
