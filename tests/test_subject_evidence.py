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

    def check(self, expected="unverified", now=NOW, **changes):
        result = analyze(self.study, dict(self.review, **changes), now=now)
        self.assertEqual(result["status"], expected)
        self.assertEqual(bool(result["receipt"]["reasons"]), expected == "unverified")
        return result

    def test_rising_with_two_creators_at_inclusive_boundaries(self):
        # Six hours of readings, four hours since the last, seven dates of posts.
        result = self.check("verified")
        receipt = result["receipt"]
        self.assertEqual(receipt["creator_count"], 2)
        self.assertEqual(receipt["views_per_hour"], 4567)
        self.assertEqual(receipt["links"], ["https://www.tiktok.com/@alpha/video/123",
                                            self.second["url"]])
        self.assertEqual(receipt["posts"][0]["creator"], "alpha")
        self.assertEqual(result["excluded"], 0)

    def test_signal_must_be_measured_rising_current_and_unflagged(self):
        for change in (dict(status="steady"), dict(status="new"), dict(status="fading"),
                       dict(status=None), dict(views_per_hour=None), dict(views_per_hour=0),
                       dict(views_per_hour=True), dict(flags=["earlier_list_filler"]),
                       dict(flags=["provisional_momentum"]), dict(flags=None),
                       dict(detected_at="2026-02-08T16:00:01Z"),
                       dict(detected_at="2026-02-08T12:00:00"),
                       dict(updated_at="2026-02-09T02:00:01Z"),
                       dict(updated_at="2026-02-08T22:00:00"),
                       dict(local_date="2026-02-07")):
            with self.subTest(change=change):
                self.check(topic=dict(self.topic, **change))
        self.check(now=NOW + timedelta(seconds=1))

    def test_same_day_and_matching_study_date(self):
        # This would be a fresh reading by age alone, but the study is yesterday.
        self.check(now=NOW + timedelta(hours=3),
                   topic=dict(self.topic, updated_at="2026-02-09T04:00:00Z"))

    def test_comparable_weekly_creator_counts_are_an_alternative(self):
        weekly = dict(name=self.topic["name"], local_date=DAY, basis="weekly_creators",
                      creators_7d=2, creators_prev_7d=0, comparable=True)
        receipt = self.check("verified", topic=weekly)["receipt"]
        self.assertEqual((receipt["creators_7d"], receipt["creators_prev_7d"]), (2, 0))
        self.assertNotIn("views_per_hour", receipt)
        for change in (dict(comparable=False), dict(comparable=1), dict(creators_7d=1),
                       dict(creators_prev_7d=2), dict(creators_prev_7d=3),
                       dict(creators_prev_7d=None), dict(creators_prev_7d=-1),
                       dict(local_date="2026-02-07")):
            with self.subTest(change=change):
                self.check(topic=dict(weekly, **change))

    def test_missing_discovery_post_coverage_or_playable_subject(self):
        self.check(playable=False)
        self.check(clips=[])
        self.steps["topics"]["status"] = "skipped"
        self.check()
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
                self.check(clips=[self.first, post("Beta", url)])
                self.check("verified", clips=[self.first, post("Beta", url, filter="direct")])

    def test_contrary_evidence_overrides_organic_and_original_claims(self):
        for change in (dict(is_paid=True), dict(flags=["paid_or_suspected"]),
                       dict(paid_signals=["sponsored"]), dict(is_eligible_for_commission=True),
                       dict(is_repost=True), dict(is_stitch=True), dict(is_duet=True),
                       dict(flags=["possible_repost_or_remix"]), dict(flags=["duplicate"])):
            with self.subTest(change=change):
                self.check(clips=[self.first, dict(self.second, **change)])

    def test_exact_claim_cannot_override_a_widened_or_unconfirmed_filter(self):
        for status in ("widened", "unverifiable", "mismatched"):
            with self.subTest(status=status):
                clip = dict(self.first, filter_status=status)
                self.check(clips=[clip, self.second])
                self.check("verified", clips=[dict(clip, filter="direct"), self.second])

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
        # Multiple independent creators can still qualify on one platform.
        self.check("verified", clips=[self.first, post("Beta", "https://tiktok.com/@beta/video/456")])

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

    def receipt(self, expected="verified", **changes):
        result = analyze(self.study, dict(self.review, **changes), now=NOW)
        self.assertEqual(result["status"], expected)
        r = result["receipt"]
        self.assertEqual(bool(r["reasons"]), expected == "unverified")
        return r

    def test_independent_adoption_without_roblox_or_growth_baseline(self):
        r = self.receipt()
        self.assertEqual(r["basis"], "culture")
        self.assertEqual(r["status"], "salient")
        self.assertEqual(r["creator_count"], 2)
        self.assertEqual(r["communities"], ["food", "travel"])
        self.assertEqual(r["days"], 2)
        self.assertEqual(r["platforms"], ["tiktok", "youtube"])
        self.assertEqual(r["platform_views"], {"tiktok": 750000, "youtube": 250000})
        self.assertEqual(r["views"], 1000000)
        self.assertEqual(r["largest_share"], .75)
        self.assertEqual(r["remaining_views"], 250000)
        self.assertIsNone(r["growth"])
        self.assertEqual(r["links"][0], "https://www.tiktok.com/@alpha/video/123")
        self.assertNotIn("roblox", r["posts"][1])

    def test_same_platform_can_have_distinct_communities(self):
        self.second["url"] = "https://tiktok.com/@beta/video/456"
        self.assertEqual(self.receipt()["platform_views"], {"tiktok": 1000000})
        self.second["community"] = " FOOD "
        r = self.receipt("unverified")
        self.assertEqual(r["community_count"], 1)
        self.assertEqual(r["creator_count"], 2)

    def test_review_of_reference_is_separate_from_game_fit(self):
        self.assertEqual(self.receipt("unverified", playable=False)["status"], "salient")
        for value in (None, False, 1, "yes"):
            r = self.receipt("unverified", salient=value)
            self.assertEqual(r["status"], "unconfirmed")
            self.receipt("unverified", playable=value)
        self.receipt("unverified", topic=dict(self.topic, kind="format"))
        self.receipt("unverified", topic=dict(self.topic, flags=["wrong_topic"]))
        self.receipt("unverified", topic=dict(self.topic, local_date="2026-02-07"))
        self.steps["topics"]["status"] = "skipped"
        self.receipt("unverified")

    def test_no_basis_bypass_on_manual_workflow(self):
        for basis in ("weekly_creators", "virlo", None):
            with self.subTest(basis=basis), self.assertRaisesRegex(ValueError, "culture"):
                self.receipt(topic=dict(self.topic, basis=basis))

    def test_no_proxy_or_unconfirmed_receipts(self):
        for change in (dict(date="2026-02-01"), dict(date="2026-02-09"),
                       dict(community=None), dict(community="YouTube Shorts"),
                       dict(subject="Different market"), dict(views=0), dict(views=True),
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
                r = self.receipt("unverified", clips=[self.first, dict(self.second, **change)])
                self.assertEqual(r["creator_count"], 1)
                self.assertEqual(r["remaining_views"], 0)
        self.second.pop("flags")
        self.receipt("unverified")

    def test_only_first_eligible_post_per_identity_counts(self):
        same_handle = dict(self.second, url="https://tiktok.com/@ALPHA/video/222")
        same_id = dict(self.second, url="https://tiktok.com/@beta/video/123")
        for second in (same_handle, same_id, dict(self.second, creator=" @Alpha")):
            with self.subTest(clip=second):
                r = self.receipt("unverified", clips=[self.first, second])
                self.assertEqual(r["views"], self.first["views"])
                self.assertEqual(r["largest_share"], 1)
        r = self.receipt(clips=[dict(self.first, is_paid=True), self.first, self.second])
        self.assertEqual(r["views"], 1000000)

    def test_skipped_platform_and_empty_sample(self):
        self.steps["youtube"]["status"] = "skipped"
        self.assertEqual(self.receipt("unverified")["creator_count"], 1)
        self.steps["tiktok"]["status"] = "skipped"
        r = self.receipt("unverified")
        self.assertEqual(r["views"], 0)
        self.assertEqual(r["communities"], [])
        self.assertIsNone(r["largest_share"])

    def test_growth_requires_matching_periods_and_exact_subject(self):
        growth = dict(metric="videos", comparable=True, period_end="2026-02-07",
                      current=300, previous=400)

        def read(**change):
            t = dict(self.topic, growth=dict(growth, **change))
            return self.receipt(topic=t)["growth"]

        self.assertEqual(read(), dict(metric="videos", period_days=7, period_end="2026-02-07",
                                      previous=400, current=300, change_pct=-25))
        self.assertIsNone(read(previous=0)["change_pct"])
        self.assertEqual(read(period_end=DAY, current=800, metric="views")["change_pct"], 100)
        for change in (dict(comparable=False), dict(comparable=1), dict(current=True),
                       dict(previous=None), dict(period_days=6), dict(period_end="2026-02-09"),
                       dict(period_end="2026-02-06"), dict(metric="percent"),
                       dict(subject="Broader category")):
            with self.subTest(change=change):
                self.assertIsNone(read(**change))

    def test_sensitive_sources_rejected(self):
        for source in ("https://localhost/test", "https://10.1.1.1/test",
                       "https://foo.local/test", "https://user:password@example.org/test",
                       "https://example.org/test?api_key=private"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.receipt(source=source)
