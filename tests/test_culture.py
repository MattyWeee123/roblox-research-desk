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
                self.assertEqual(culture.main(["--lookup", "tiktok", "search", "two words"]), 0)
            paid.assert_not_called()
            cred.assert_not_called()
        doc = json.loads(out.getvalue().splitlines()[0])
        self.assertEqual(doc["credits"], 0)
        self.assertEqual(doc["credits_per_lookup"], 1)
        self.assertEqual(set(doc["platforms"]), {"tiktok","instagram","youtube"})
        self.assertIn("roblox_trends.py", doc["first"])

    def test_window_and_coverage(self):
        plan = list(culture.discovery(NOW))
        for i, platform in enumerate(culture.PLATFORMS):
            recent, past, search = plan[3*i:3*i+3]
            for item, a, b in ((recent,"2025-12-26","2026-01-01"),(past,"2025-12-19","2025-12-25")):
                self.assertEqual(urlsplit(item[2]).path, f"/v1/{platform}/hashtags")
                params = parse_qs(urlsplit(item[2]).query)
                self.assertEqual(params["limit"], ["100"])
                self.assertEqual(params["start_date"], [a])
                self.assertEqual(params["end_date"], [b])
                self.assertEqual(params["limit"], ["100"])
            self.assertEqual(search[3]["platforms"], [platform])
            self.assertEqual(search[3]["sort"], "rising")
            self.assertEqual(search[3]["content_types"], ["video"])
            self.assertNotIn("topics", search[3])

    def test_unknown_growth_and_missing_charts(self):
        def fetch(url, body):
            if body:
                return {"data":{"videos":[], "not_applied":["geography"], "has_more": True}}
            if "/instagram/" in url:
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
        self.assertFalse(result["platforms"]["instagram"]["chart"])

    def test_broad_visibility_is_not_recall(self):
        platforms = {name: {"videos": {"videos": [{}]*25, "total": total}}
                     for name, total in zip(culture.PLATFORMS, (87761, 10691, 79713))}
        report = culture.visibility(platforms)
        self.assertEqual(report["combined"], dict(rows=75, matches=178165, page_pct=0.0421))
        self.assertIsNone(report["trend_recall"])
        platforms["instagram"] = {}
        self.assertIsNone(culture.visibility(platforms)["combined"])
        self.assertIsNone(culture.visibility(platforms)["by_platform"]["instagram"]["rows"])
        self.assertEqual(culture.page({"videos": [], "overview": {"total": 0}},
                                      "tiktok", NOW)["overview"], {"total": 0})

    def test_creator_context_only_for_requested_handle(self):
        self.assertEqual(culture.lookup("tiktok","creator_videos","@a.b"),
                         "/v1/raw/tiktok/creator/a.b/videos")
        for term in ["..", "../handle", "a?x=b", "@@x", "x/y"]:
            with self.assertRaises(ValueError):
                culture.lookup("tiktok", "creator_videos", term)
        rows = [{"author": {"handle": "A.b"}}, {"author": {"handle": "bad"}}, {}]
        with patch("culture.social.video", return_value=dict(url="public", flags=[])):
            self.assertEqual(culture.lookup_result("tiktok","creator_videos",rows,"@a.b"), rows[:1])

    def test_raw_lookup_safety(self):
        self.assertEqual(culture.lookup("instagram", "search", "a & b"),
                         "/v1/raw/instagram/search?q=a+%26+b")
        with patch("culture.live_key") as key:
            for cmd in (["--step","3"], ["--lookup","tiktok","search","x"],
                        ["--step","3","--lookup","youtube","transcript","invalid"],
                        ["--step","3","--lookup","instagram","transcript","x"],
                        ["--step","3","--compare-tag","example"]):
                with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                    culture.main(["--live","fake", *cmd])
            key.assert_not_called()
        for args in (("instagram","transcript","abc"), ("tiktok","detail","id&secret"),
                     ("reddit","search","x"), ("instagram","unknown","123")):
            with self.assertRaises(ValueError):
                culture.lookup(*args)

    def test_reject_inactive_runs_before_key_access(self):
        run = dict(finished=True, date="2026-01-02", workflow="manual-culture-v6")
        with patch("culture.tracker.read",return_value=run), patch("culture.virlo_access.credential") as key:
            with self.assertRaises(ValueError):
                culture.live_key("demo","culture",45)
            key.assert_not_called()

    def test_links_lists_only_manual_starts(self):
        out = StringIO()
        with patch("culture.http.client.HTTPSConnection") as network, \
             patch("culture.virlo_access.credential") as cred, redirect_stdout(out):
            self.assertEqual(culture.main(["--links"]), 0)
            network.assert_not_called()
            cred.assert_not_called()
        result = json.loads(out.getvalue())
        self.assertEqual(result["posts_collected"], 0)
        self.assertEqual(result["credits"], 0)
        self.assertEqual(result["links"], {"tiktok":"https://www.tiktok.com/explore",
                                           "instagram":"https://www.instagram.com/reels/",
                                           "youtube":"https://www.youtube.com/shorts/"})

    def test_broad_and_targeted_results_reject_other_sources_and_non_video(self):
        reel = dict(platform="instagram", url="https://www.instagram.com/reel/abc/")
        tiktok = dict(platform="tiktok", url="https://www.tiktok.com/@a/video/123")
        short = dict(platform="youtube", url="https://www.youtube.com/shorts/abcdefghijk")
        other = [dict(platform="youtube", url="https://www.youtube.com/watch?v=abcdefghijk"),
                 dict(platform="youtube", url="https://youtu.be/abcdefghijk"),
                 dict(platform="youtube", url="https://www.youtube.com/shorts/bad"),
                 dict(platform="instagram", url="https://www.instagram.com/p/demo/"),
                 dict(platform="tiktok", url="https://www.tiktok.com/@a/photo/123")]
        rows = [*other, reel, tiktok, short, reel, tiktok, short]
        for row in (reel, tiktok, short):
            site = row["platform"]
            page = culture.page({"videos":rows,"overview":{"total":len(rows)}}, site, NOW)
            self.assertEqual(page["excluded"],len(rows)-1)
            self.assertEqual(len(page["videos"]),1)
            self.assertEqual(page["videos"][0]["url"],row["url"].rstrip("/"))
            self.assertIsNone(page["overview"])
            self.assertEqual(culture.lookup_result(site, "search", rows), [row])
            self.assertEqual(culture.lookup_result(site, "detail", row), row)
            for bad in other:
                with self.assertRaises(ValueError):
                    culture.lookup_result(site, "detail", bad)

    def test_shorts_lookup_and_transcript_identity(self):
        vid = "abcdefghijk"
        for action, path in (("transcript", "video/transcript"), ("comments", "video/comments"),
                             ("detail", "video")):
            self.assertEqual(culture.lookup("youtube", action, vid), f"/v1/raw/youtube/{path}?id={vid}")
        self.assertEqual(culture.lookup("youtube", "search", "two words"),
                         "/v1/raw/youtube/search?q=two+words")
        transcript = dict(platform="youtube", video_id=vid, has_transcript=False, text="")
        self.assertEqual(culture.lookup_result("youtube", "transcript", transcript, vid), transcript)
        for bad in (dict(transcript, platform="tiktok"), dict(transcript, video_id="wrong"), []):
            with self.assertRaises(ValueError):
                culture.lookup_result("youtube", "transcript", bad, vid)
        with self.assertRaises(ValueError):
            culture.lookup_result("youtube", "detail", dict(id=vid, platform="youtube",
                                  url=f"https://www.youtube.com/shorts/{vid}"), "other")

    def test_free_discovery_no_credentials(self):
        with patch("culture.shortlists.supplement", return_value={"total": 3}) as feeds, \
                patch("culture.live_key", side_effect=AssertionError), redirect_stdout(StringIO()) as out:
            self.assertEqual(culture.main(["--free"]), 0)
            self.assertEqual(json.loads(out.getvalue())["discovery"]["total"], 3)
            self.assertEqual(feeds.call_args.args[0], {})

    @patch("culture.shortlists.supplement", return_value={"total":5})
    def test_batch_and_followup_reservations(self, feeds):
        def fake_request(key, url, body=None):
            return {"data":{"videos":[]} if body else []}
        with patch("culture.save_search") as logged, patch("culture.live_key", return_value="test") as reserve, \
             patch("culture.request", side_effect=fake_request) as request, redirect_stdout(StringIO()):
            with self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                culture.main(["--live","demo"])
            reserve.assert_not_called()
            request.assert_not_called()
            self.assertEqual(culture.main(["--live","demo","--step","4","--lookup",
                                           "instagram","search","test"]), 0)
            reserve.assert_called_with("demo", "check4", 1)
            logged.assert_called_once_with("demo",4,"instagram","test",[])
            self.assertEqual(request.call_count,1)
            feeds.assert_not_called()
