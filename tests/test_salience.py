"""Adversarial cases for legacy subject receipts. Fully synthetic examples."""
from datetime import datetime, timezone
from copy import deepcopy
from unittest import TestCase

from subject_evidence import analyze, evidence_only
from salience import VERSION
import format_evidence

NOW = datetime(2026, 12, 15, 17, tzinfo=timezone.utc)


def example():
    name = "Secret color"
    source = dict(subject=name, date="2026-12-12", context="A new name for a color", flags=[])
    posts = []
    for i in range(5):
        posts.append(dict(creator=f"person{i}", owner=f"owner{i}", work=f"work{i}",
                          subject=name, community=("music", "gardening")[i % 2],
                          use=("song", "garden tour")[i % 2], date=f"2026-12-{10+i}",
                          views=300000, matches=True, original=True, organic=True, filter="direct",
                          url=f"https://www.tiktok.com/@person{i}/video/10{i}", flags=[],
                          reviewed=True, basis="transcript", conflict=False, second_check=True,
                          context=f"Original demonstration {i}"))
    posts.append(dict(posts[0], creator="artist6", owner="artist6", work="related work",
                      url="https://www.instagram.com/reel/Video1/",date="2026-12-12",
                      views=80000))
    return dict(topic=dict(name=name, kind="meme", basis="culture", local_date="2026-12-15", flags=[]),
                source=posts[0]["url"], clips=posts, adverse_review=True, unresolved=[],
                discovery=dict(source, url=posts[0]["url"], open_search=True))


class SalienceTests(TestCase):
    def check(self, r, expected=False):
        result = evidence_only(r, now=NOW)
        self.assertEqual(result["status"], "reviewed" if expected else "incomplete", result)
        return result["receipt"]

    def test_descriptive_counts_and_separate_game_fit(self):
        r = example()
        receipt = self.check(r, True)
        self.assertEqual(receipt["audit"]["groups"]["tiktok"]["plays_without_biggest"], 1200000)
        self.assertIsNone(receipt["growth"])
        run = dict(workflow=VERSION, date="2026-12-15",
                   stages=[dict(tasks=[dict(id="trend."+name, status="done")
                                       for name in ("topics", "tiktok", "instagram")])])
        self.assertEqual(analyze(run,r,now=NOW)["status"], "incomplete")
        self.assertEqual(analyze(run,dict(r,playable=True),now=NOW)["status"], "reviewed")

    def test_one_hit_shows_reliance_without_a_verdict(self):
        r = example()
        for p in r["clips"]:
            p["views"] = 100
        r["clips"][0]["views"] = 90000000
        group = self.check(r, True)["audit"]["groups"]["tiktok"]
        self.assertEqual(group["plays_without_biggest"], 400)
        self.assertNotIn("role", group)
        self.assertNotIn("failures", group)

    def test_not_a_vote_or_format(self):
        r = example()
        r["salient"] = True
        for key, bad in (("kind","format"),("kind","marketing format"),("flags",["uncertain"])):
            self.check(dict(r, topic=dict(r["topic"], **{key:bad})))
        for field,bad in (("discovery",{}),("adverse_review",False),
                          ("unresolved",["possibly the same campaign"])):
            self.check(dict(r,**{field:bad}))

    def test_off_platform_and_nonvideo_discovery_rejected(self):
        r = example()
        for bad in ("https://news.org/list2", "https://en.wikipedia.org/wiki/Test",
                    "https://www.tiktok.com/@maker/photo/123", "https://www.instagram.com/p/sample/",
                    "https://www.youtube.com/watch?v=abcdefghijk", "https://www.instagram.com/explore/"):
            self.check(dict(r,source=bad))
            self.check(dict(r,discovery=dict(r["discovery"],url=bad)))
        for field,bad in (("date","2026-12-07"),("subject","Similar object"),
                          ("flags",["ad"]),("open_search",False)):
            self.check(dict(r,discovery=dict(r["discovery"], **{field:bad})))

    def test_single_service_and_zero_views_are_observations(self):
        r = example()
        clip = dict(r["clips"][0], views=0)
        for count in (1, 20):
            receipt = self.check(dict(r, clips=[clip] * count), True)
            self.assertEqual(receipt["creator_count"], 1)
            self.assertEqual(receipt["platform_views"], {"tiktok": 0})
            self.assertIsNone(receipt["audit"]["corroboration"])
            self.assertEqual(receipt["audit"]["groups"]["tiktok"]["plays_without_biggest"], 0)

    def test_external_articles_do_not_count_as_uses(self):
        r = example()
        for bad in ("https://www.youtube.com/watch?v=abcdefghijk", "https://www.tiktok.com/@other/photo/747",
                    "https://www.instagram.com/p/sample/", "https://news.org/story"):
            r["clips"][-1]["url"] = bad
            self.assertEqual(self.check(r, True)["platforms"], ["tiktok"])

    def test_duplicates_ambiguities_and_missing_evidence(self):
        r = example()
        for field,bad in (("owner","OWNER0"),("work","WORK0"),("creator","@person0"),
                          ("basis","caption"),("is_paid",True),("flags",["unknown"]),
                          ("is_stitch",True),("is_crosspost",True),("is_remix",True),
                          ("evidence",""),("second_check",False),("conflict",True),
                          ("date","2026-12-15"),("date","2026-12-07")):
            scenario = deepcopy(r)
            scenario["clips"][-1][field] = bad
            self.assertEqual(self.check(scenario, True)["creator_count"], 5)
        repeated = dict(r["clips"][0], creator="other", owner="other", work="other")
        self.assertEqual(self.check(dict(r, clips=r["clips"][:4] + [repeated]), True)["creator_count"], 4)

    def test_single_date_community_and_use_are_descriptive(self):
        r = example()
        for i, clip in enumerate(r["clips"]):
            clip.update(community=("food", "home cooking")[i%2], date="2026-12-08", use="song")
        group = self.check(r, True)["audit"]["groups"]["tiktok"]
        self.assertEqual(group["communities"], {"cooking": 5})
        self.assertEqual(group["uses"], 1)
        self.assertEqual(group["by_date"], {"2026-12-08": {"creators": 5, "plays": 1500000}})

    def test_recycled_receipts_and_mismatched_video(self):
        r = example()
        for i,p in enumerate(r["clips"]):
            p["evidence"] = f"https://index.org/work/%30/?v={i}#item"
        self.assertEqual(self.check(r)["creator_count"], 0)
        r = example()
        for link in ("https://www.tiktok.com/@another/video/100",
                     "https://www.tiktok.com/@person0/video/101",
                     "https://www.youtube.com/shorts/abcdefghijk"):
            r["clips"][0]["evidence"] = link
            self.assertEqual(self.check(r, True)["creator_count"], 5)
        r["clips"][0]["evidence"] = r["clips"][0]["url"]
        self.assertEqual(self.check(r, True)["creator_count"], 6)

    def test_views_stay_with_their_platform(self):
        r = example()
        r["clips"][1].update(url="https://www.instagram.com/reel/Different/", views=9999999)
        result = self.check(r, True)
        self.assertEqual(result["platform_views"], {"tiktok": 1200000, "instagram": 10079999})
        self.assertNotIn("views", result)

    def test_no_growth_from_missing_or_different_coverage(self):
        r=example()
        good=dict(current=37,previous=28,metric="creators",comparable=True,
                  exact=True,complete_days=14,subject=r["topic"]["name"],
                  period_end="2026-12-14",source="https://api.virlo.ai/v1/tiktok/hashtags",
                  platform="tiktok")
        for field,bad in (("period_end","2026-12-15"),("exact",None),("subject","broad tag"),
                          ("complete_days",13),("source",None),("platform","youtube"),
                          ("source","https://en.wikipedia.org/wiki/Test"),("platform","instagram")):
            r["topic"]["growth"]=dict(good,**{field:bad})
            self.assertIsNone(self.check(r,True)["growth"])
        r["topic"]["growth"]=good
        self.assertAlmostEqual(self.check(r,True)["growth"]["change_pct"],100*9/28)

    def test_legacy_vote_is_ignored_in_both_directions(self):
        r = example()
        for vote in (True, False, None):
            self.assertEqual(self.check(dict(r, salient=vote), True), self.check(r, True))
            self.check(dict(r, clips=[], salient=vote))

    def test_order_does_not_select_a_larger_second_post(self):
        r = example()
        r["clips"].insert(0, dict(r["clips"][0], date="2026-12-14", views=80_000_000,
                                  url="https://www.tiktok.com/@person0/video/202"))
        result = self.check(r, True)
        self.assertNotIn("views", result)
        self.assertEqual(result["platform_views"]["tiktok"], 1_500_000)
        self.assertEqual(result["posts"][0]["date"], "2026-12-10")

    def test_today_can_source_a_discovery_but_not_contribute_plays(self):
        r = example()
        r["discovery"]["date"] = "2026-12-15"
        self.check(r, True)
        self.check(dict(r, discovery=dict(r["discovery"], date="2026-12-16")))
        r["clips"][-1]["date"] = "2026-12-15"
        self.assertEqual(self.check(r, True)["platforms"], ["tiktok"])

    def test_marketing_format_allows_shorts_but_not_watch_links(self):
        run = dict(workflow=VERSION, date="2026-12-15",
                   stages=[dict(tasks=[dict(id="trend."+name, status="done")
                                       for name in ("formats","tiktok","instagram","youtube")])])
        sample = dict(name="Example",source=example()["source"],constant="scene",swap="color",
                      hook="before",action="tap",payoff="after",clips=[])
        short = "https://www.youtube.com/shorts/abcdefghijk"
        sample.update(source=short)
        watch = "https://www.youtube.com/watch?v=abcdefghijk"
        for bad in (dict(source=watch), dict(clips=[dict(url=watch)])):
            with self.assertRaises(ValueError):
                format_evidence.analyze(run,dict(sample,**bad))
        self.assertEqual(format_evidence.analyze(run,sample)["status"],"unverified")

    def test_short_is_counted_and_v8_scope_unchanged(self):
        r = example()
        for i,p in enumerate(r["clips"][:5]):
            p.update(url=f"https://www.youtube.com/shorts/abcdefghij{i}")
        r["source"]=r["discovery"]["url"]=r["clips"][0]["url"]
        group = self.check(r,True)["audit"]["groups"]["youtube"]
        self.assertEqual(group["creators"], 5)
        run = dict(workflow="manual-culture-v8", date="2026-12-15",
                   stages=[dict(tasks=[dict(id="trend."+name, status="done")
                                       for name in ("topics", "tiktok", "instagram", "youtube")])])
        self.assertEqual(analyze(run,dict(r,playable=True),now=NOW)["status"], "incomplete")

    def test_third_platform_dedup_and_source_identity(self):
        r=example()
        extra=dict(r["clips"][-1],url="https://www.youtube.com/shorts/abcdefghijk", date="2026-12-14")
        r["clips"].append(extra)
        self.assertEqual(self.check(r,True)["creator_count"],6)
        extra.update(owner="otherchannel",creator="otherchannel",work="new work")
        check=self.check(r,True)
        self.assertEqual(check["creator_count"],7)
        self.assertEqual(check["audit"]["groups"]["youtube"]["creators"], 1)
        extra["evidence"]="https://www.youtube.com/shorts/11111111111?v=abcdefghijk"
        self.assertEqual(self.check(r,True)["creator_count"],6)


class RobloxSourceTests(TestCase):
    def test_same_run_game_binding_without_turning_it_into_a_social_vote(self):
        sample=example()
        url="https://www.roblox.com/games/101"
        steps=[dict(id="trend."+name,status="done") for name in ("scan","search","topics","tiktok","instagram")]
        run=dict(workflow=VERSION,date="2026-12-15",stages=[dict(tasks=steps)],
                 roblox_sources={"secret color":[url]})
        sample["playable"]=True
        for bad in (sample["source"],url+"0","https://www.roblox.com/games/111"):
            sample["discovery"]["url"]=bad
            self.assertEqual(analyze(run,sample,now=NOW)["status"],"incomplete")
        sample["discovery"]["url"]=url
        self.assertEqual(analyze(run,sample,now=NOW)["status"],"reviewed")
        sample["clips"].pop()
        self.assertEqual(analyze(run,sample,now=NOW)["status"],"reviewed")
        sample["clips"].clear()
        self.assertEqual(analyze(run,sample,now=NOW)["status"],"incomplete")
