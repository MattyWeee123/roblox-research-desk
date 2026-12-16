"""Synthetic subject receipts. No live requests or changes to the desk."""
from datetime import datetime, timedelta, timezone
from unittest import TestCase

from subject_evidence import analyze


# The UTC date has rolled over but the study day in New York has not.
NOW = datetime(2026, 2, 9, 2, tzinfo=timezone.utc)
DAY = "2026-02-08"


def post(creator, url, **changes):
    return dict(dict(creator=creator, url=url, date=DAY, subject="Night market",
                     filter="exact", roblox=True, matches=True, original=True,
                     organic=True), **changes)


class SubjectEvidenceTests(TestCase):
    def setUp(self):
        self.steps = {key: dict(id="trend." + key, status="done")
                      for key in ("topics", "tiktok", "youtube", "instagram")}
        self.study = dict(date=DAY, stages=[dict(tasks=list(self.steps.values()))])
        self.topic = dict(name="Night market", local_date=DAY, status="rising",
                          detected_at="2026-02-08T16:00:00Z",
                          updated_at="2026-02-08T17:00:00-05:00",
                          views_per_hour=4567, flags=[])
        self.first = post("@Alpha", "https://tiktok.com/@alpha/video/123?ref=test")
        self.second = post("Beta", "https://www.youtube.com/shorts/abcdefghijk",
                           filter="direct", date="2026-02-02", subject="NIGHT  market")
        self.review = dict(topic=self.topic, source="https://virlo.ai/trending",
                           playable=True, clips=[self.first, self.second])

    def check(self, expected="reviewed", now=NOW, **changes):
        result = analyze(self.study, dict(self.review, **changes), now=now)
        self.assertEqual(result["status"], expected)
        self.assertEqual(bool(result["receipt"]["reasons"]), expected == "incomplete")
        return result

    def test_legacy_rate_and_inclusive_study_week(self):
        result = self.check("reviewed")
        receipt = result["receipt"]
        self.assertEqual(receipt["creator_count"], 2)
        self.assertEqual(receipt["views_per_hour"], 4567)
        self.assertEqual(receipt["links"], ["https://www.tiktok.com/@alpha/video/123",
                                            self.second["url"]])
        self.assertEqual(receipt["posts"][0]["creator"], "alpha")
        self.assertEqual(result["excluded"], 0)

    def test_provider_status_age_and_velocity_do_not_decide_reach(self):
        for status in ("rising", "steady", "new", "fading", None):
            for stamp in ("2026-02-08T21:59:59Z", "2026-01-01T00:00:00Z"):
                topic = dict(self.topic, status=status, detected_at=stamp, views_per_hour=0)
                self.assertEqual(self.check(topic=topic)["receipt"]["views_per_hour"], 0)
        self.assertEqual(self.check(now=NOW + timedelta(minutes=20))["receipt"]["views_per_hour"], 4567)

    def test_invalid_provider_metrics_are_not_used(self):
        for change in (dict(views_per_hour=None), dict(views_per_hour=True), dict(flags=None),
                       dict(detected_at="2026-02-08T22:00:01Z"),
                       dict(detected_at="2026-02-08T12:00:00"),
                       dict(updated_at="2026-02-09T02:00:01Z"),
                       dict(updated_at="2026-02-08T22:00:00")):
            with self.subTest(change=change):
                self.assertNotIn("views_per_hour", self.check(topic=dict(self.topic, **change))["receipt"])
        self.check("incomplete", topic=dict(self.topic, flags=["source issue"]))

    def test_same_day_and_matching_study_date(self):
        self.check("incomplete", now=NOW + timedelta(hours=3),
                   topic=dict(self.topic, updated_at="2026-02-09T04:00:00Z"))
        self.check("incomplete", topic=dict(self.topic, local_date="2026-02-07"))

    def test_weekly_creator_counts_are_observations_only(self):
        weekly = dict(name=self.topic["name"], local_date=DAY, basis="weekly_creators",
                      creators_7d=1, creators_prev_7d=0, comparable=True)
        for current, previous in ((1, 0), (0, 0), (0, 9), (17, 17)):
            r = self.check(topic=dict(weekly, creators_7d=current, creators_prev_7d=previous))["receipt"]
            self.assertEqual((r["creators_7d"], r["creators_prev_7d"]), (current, previous))
            self.assertNotIn("views_per_hour", r)
        for change in (dict(comparable=False), dict(comparable=1), dict(creators_prev_7d=None),
                       dict(creators_prev_7d=-1), dict(creators_7d=True)):
            with self.subTest(change=change):
                self.assertNotIn("creators_7d", self.check(topic=dict(weekly, **change))["receipt"])

    def test_missing_discovery_post_coverage_or_playable_subject(self):
        self.check("incomplete", playable=False)
        self.check("incomplete", clips=[])
        self.steps["topics"]["status"] = "skipped"
        self.check("incomplete")
        self.steps["topics"]["status"] = "done"
        self.steps["youtube"]["status"] = "skipped"
        self.assertEqual(self.check()["receipt"]["creator_count"], 1)

    def test_exclude_out_of_window_or_unconfirmed_posts(self):
        for change in (dict(date="2026-02-01"), dict(date="2026-02-09"),
                       dict(subject="Christmas lights"), dict(filter="widened"),
                       dict(filter="unverifiable"), dict(roblox=False), dict(matches=False),
                       dict(original=False), dict(organic=False), dict(organic=None),
                       dict(original=1)):
            with self.subTest(change=change):
                result = self.check(clips=[self.first, dict(self.second, **change)])
                self.assertEqual(result["excluded"], 1)
                self.assertEqual(result["receipt"]["creator_count"], 1)

    def test_carousels_need_a_direct_check_on_each_platform(self):
        for url in ("https://www.instagram.com/p/beta_2/",
                    "https://www.tiktok.com/@beta/photo/234"):
            with self.subTest(url=url):
                self.assertEqual(self.check(clips=[self.first, post("Beta", url)])["excluded"], 1)
                self.assertEqual(self.check(clips=[self.first, post("Beta", url, filter="direct")])["excluded"], 0)

    def test_contrary_evidence_overrides_organic_and_original_claims(self):
        for change in (dict(is_paid=True), dict(flags=["paid_or_suspected"]),
                       dict(paid_signals=["sponsored"]), dict(is_eligible_for_commission=True),
                       dict(is_repost=True), dict(is_stitch=True), dict(is_duet=True),
                       dict(flags=["possible_repost_or_remix"]), dict(flags=["duplicate"])):
            with self.subTest(change=change):
                self.assertEqual(self.check(clips=[self.first, dict(self.second, **change)])["excluded"], 1)

    def test_exact_claim_cannot_override_a_widened_or_unconfirmed_filter(self):
        for status in ("widened", "unverifiable", "mismatched"):
            with self.subTest(status=status):
                clip = dict(self.first, filter_status=status)
                self.assertEqual(self.check(clips=[clip, self.second])["excluded"], 1)
                self.assertEqual(self.check(clips=[dict(clip, filter="direct"), self.second])["excluded"], 0)

    def test_handle_claimed_by_another_canonical_creator(self):
        one = dict(self.first, creator="Jane")
        other = post("ALPHA", "https://www.tiktok.com/@other/video/456")
        for clips in ([one, other], [other, one]):
            with self.subTest(clips=clips):
                self.assertEqual(self.check(clips=clips)["receipt"]["creator_count"], 1)

    def test_cross_posts_repeated_ids_and_duplicate_handles_count_once(self):
        for other in (dict(self.second, creator=" @ALPHA "),
                      post("Beta", "https://www.tiktok.com/@beta/video/123"),
                      post("Other alias", "https://www.tiktok.com/@ALPHA/video/456")):
            with self.subTest(other=other):
                result = self.check(clips=[self.first, other])
                self.assertEqual(result["receipt"]["creator_count"], 1)
        # Distinct creators stay visible on the same platform.
        self.check("reviewed", clips=[self.first, post("Beta", "https://tiktok.com/@beta/video/456")])

    def test_missing_identity_and_malformed_sources_fail_closed(self):
        for change in (dict(clips=[dict(self.first, creator="@")]),
                       dict(clips=[{k: v for k, v in self.first.items() if k != "creator"}]),
                       dict(clips=[post("Alpha", "https://www.tiktok.com/@alpha")]),
                       dict(source="http://example.org/"), dict(source="https://user@example.org/"),
                       dict(topic=dict(self.topic, basis="raw_views")), dict(clips=None),
                       dict(clips=[dict(self.first, flags="paid_or_suspected")])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check(**change)


class CultureEvidenceTests(TestCase):
    def setUp(self):
        self.steps = {key: dict(id="trend." + key, status="done")
                      for key in ("topics", "tiktok", "youtube", "instagram")}
        self.study = dict(date=DAY, workflow="manual-culture-v6",
                          stages=[dict(tasks=list(self.steps.values()))])
        self.topic = dict(name="Night market", local_date=DAY, basis="culture")
        shared = dict(subject="night market", date=DAY, filter="direct", reviewed=True,
                      matches=True, original=True, organic=True, flags=[])
        self.first = dict(shared, creator="@alpha", community="Food", views=750000,
                          url="https://tiktok.com/@alpha/video/123?ref=sharing")
        self.second = dict(shared, creator="Beta", community="Travel", views=250000,
                           url="https://www.youtube.com/shorts/abcdefghijk")
        self.second.update(date="2026-02-02", roblox=False)
        self.review = dict(topic=self.topic, source="https://example.org/subject",
                           salient=True, playable=True, clips=[self.first, self.second])

    def receipt(self, expected="reviewed", **changes):
        result = analyze(self.study, dict(self.review, **changes), now=NOW)
        self.assertEqual(result["status"], expected)
        r = result["receipt"]
        self.assertEqual(bool(r["reasons"]), expected == "incomplete")
        return r

    def test_independent_adoption_without_roblox_or_growth_baseline(self):
        r = self.receipt()
        self.assertEqual(r["basis"], "culture")
        self.assertEqual(r["status"], "reviewed")
        self.assertEqual(r["creator_count"], 2)
        self.assertEqual(r["communities"], ["food", "travel"])
        self.assertEqual(r["days"], 2)
        self.assertEqual(r["platforms"], ["tiktok", "youtube"])
        self.assertEqual(r["platform_views"], {"tiktok": 750000, "youtube": 250000})
        self.assertNotIn("views", r)
        self.assertIsNone(r["growth"])
        self.assertEqual(r["links"][0], "https://www.tiktok.com/@alpha/video/123")
        self.assertNotIn("roblox", r["posts"][1])

    def test_same_platform_can_have_distinct_communities(self):
        self.second["url"] = "https://tiktok.com/@beta/video/456"
        self.assertEqual(self.receipt()["platform_views"], {"tiktok": 1000000})
        self.second["community"] = " FOOD "
        r = self.receipt()
        self.assertEqual(r["community_count"], 1)
        self.assertEqual(r["creator_count"], 2)

    def test_review_of_reference_is_separate_from_game_fit(self):
        for value in (None, False, 1, "yes"):
            self.assertEqual(self.receipt(salient=value), self.receipt())
            self.receipt("incomplete", playable=value)
        self.receipt("incomplete", topic=dict(self.topic, kind="format"))
        self.receipt("incomplete", topic=dict(self.topic, flags=["wrong_topic"]))
        self.receipt("incomplete", topic=dict(self.topic, local_date="2026-02-07"))
        self.steps["topics"]["status"] = "skipped"
        self.receipt("incomplete")

    def test_no_basis_bypass_on_manual_workflow(self):
        for basis in ("weekly_creators", "virlo", None):
            with self.subTest(basis=basis), self.assertRaisesRegex(ValueError, "culture"):
                self.receipt(topic=dict(self.topic, basis=basis))

    def test_no_proxy_or_unconfirmed_receipts(self):
        for change in (dict(date="2026-02-01"), dict(date="2026-02-09"),
                       dict(community=None), dict(community="YouTube Shorts"),
                       dict(subject="Different market"), dict(views=True),
                       dict(views=123.5), dict(views=-1), dict(views=None),
                       dict(matches=False), dict(original=False), dict(organic=False),
                       dict(community="unknown"), dict(reviewed=False),
                       dict(reviewed=1), dict(filter="widened"), dict(is_remix=True),
                       dict(is_repost=True), dict(is_duet=True), dict(is_stitch=True),
                       dict(is_paid=True), dict(paid_signals=["affiliate"]),
                       dict(is_eligible_for_commission=True), dict(is_duplicate=True),
                       dict(is_crosspost=True), dict(is_sponsored=True),
                       dict(flags=["unknown_creator"]), dict(flags=["duplicate"])):
            with self.subTest(change=change):
                r = self.receipt(clips=[self.first, dict(self.second, **change)])
                self.assertEqual(r["creator_count"], 1)
                self.assertEqual(r["platform_views"], {"tiktok": 750000})
        self.second.pop("flags")
        self.assertEqual(self.receipt()["creator_count"], 1)

    def test_only_first_eligible_post_per_identity_counts(self):
        same_handle = dict(self.second, url="https://tiktok.com/@ALPHA/video/222")
        same_id = dict(self.second, url="https://tiktok.com/@beta/video/123")
        for second in (same_handle, same_id, dict(self.second, creator=" @Alpha")):
            with self.subTest(clip=second):
                r = self.receipt(clips=[self.first, second])
                self.assertEqual(r["platform_views"], {"tiktok": self.first["views"]})
                self.assertEqual(r["creator_count"], 1)
        r = self.receipt(clips=[dict(self.first, is_paid=True), self.first, self.second])
        self.assertEqual(r["platform_views"], {"tiktok": 750000, "youtube": 250000})

    def test_skipped_platform_and_empty_sample(self):
        self.steps["youtube"]["status"] = "skipped"
        self.assertEqual(self.receipt()["creator_count"], 1)
        self.steps["tiktok"]["status"] = "skipped"
        r = self.receipt("incomplete")
        self.assertEqual(r["platform_views"], {})
        self.assertEqual(r["communities"], [])

    def test_growth_requires_matching_periods_and_exact_subject(self):
        growth = dict(metric="videos", comparable=True, period_end=DAY,
                      current=300, previous=400)

        def read(**change):
            t = dict(self.topic, growth=dict(growth, **change))
            return self.receipt(topic=t)["growth"]

        self.assertEqual(read(), dict(metric="videos", period_days=7, period_end=DAY,
                                      previous=400, current=300, change_pct=-25))
        self.assertIsNone(read(previous=0)["change_pct"])
        self.assertEqual(read(period_end=DAY, current=800, metric="views")["change_pct"], 100)
        for change in (dict(comparable=False), dict(comparable=1), dict(current=True),
                       dict(previous=None), dict(period_days=6), dict(period_end="2026-02-09"),
                       dict(period_end="2026-02-07"), dict(metric="percent"),
                       dict(subject="Broader category")):
            with self.subTest(change=change):
                self.assertIsNone(read(**change))

    def test_sensitive_sources_rejected(self):
        for source in ("https://localhost/test", "https://10.1.1.1/test",
                       "https://foo.local/test", "https://user:password@example.org/test",
                       "https://example.org/test?api_key=private"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.receipt(source=source)
