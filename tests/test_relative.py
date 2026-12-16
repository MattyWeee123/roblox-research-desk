"""Small synthetic examples exercise comparison behavior, never popularity bars."""
from datetime import date, datetime, timezone
from pathlib import Path
import tempfile
from unittest import TestCase
import json

import relative as study
import weekly_topics as weekly


def catalog():
    def game(name, owner, charts, ccu):
        return dict(name=name, ranks=charts, owner=owner, playing=ccu, url='https://www.roblox.com/games/1')
    return dict(games={
        "1":game("fire", "A", {"up-and-coming":1, "top-trending":1}, 20),
        "2":game("fire moon", "A", {"top-trending":4}, 0),
        "3":game("moon", "B", {"top-earning":9}, 100),
    }, emotes={"items":[{"id":1}]})


def inventory():
    return [dict(term=t, kind="object", ids=ids, emotes=em, note=t)
            for t, ids, em in [("moon", ["2","3"], []), ("fire", ["1","2"], []), ("tide", [], ["1"])]]


def week(term, counts):
    data = dict(applied=["tiktok","about: "+term], not_applied=[],
                overview=dict(posted_by_week=[dict(week_start=w, videos=v) for w,v in
                                              zip(["2026-11-30","2026-12-07"],counts)]))
    return weekly.digest(weekly.query(term), data, datetime(2026,12,16,tzinfo=timezone.utc))


class RankingTests(TestCase):
    def test_ties_owner_dedup_and_emote(self):
        rows = study.discovery(catalog(), study.keyed(inventory()))
        self.assertEqual([(r["term"],r["rank"],r["all_rank"]) for r in rows],
                         [("fire",1,2), ("moon",1,1), ("tide",3,3)])
        self.assertEqual(rows[0]["owners"],1)
        self.assertEqual(rows[1]["trending"],4)
        self.assertIsNone(rows[2]["players"])

    def test_no_filter_on_small_counts(self):
        rows = [{"term":"a"},{"term":"b"},{"term":"c"},{"term":"d"}]
        study.weekly_metrics(rows, [week("a",[0,1]), week("b",[2,1]), week("c",[3])])
        self.assertEqual([r["delta"] for r in rows],[1,-1,None,None])
        self.assertIsNone(rows[0]["change_pct"])
        self.assertEqual(rows[1]["delta"],-1)
        self.assertIsNone(rows[2]["weekly"])

    def test_widened_filters_and_unfinished_weeks(self):
        row = {"term":"a"}
        source=week("a",[3,8])
        source.update(not_applied=["widened"])
        study.weekly_metrics([row], [source])
        self.assertIsNone(row["delta"])
        source.update(observed="2026-12-08T09:00:00Z")
        with self.assertRaises(ValueError):
            study.weekly_metrics([row], [source])

    def test_missing_inventory_or_untraceable(self):
        with self.assertRaises(ValueError):
            study.keyed(inventory()*2)
        for edit in ({"ids":["unknown"]}, {"term":"unrelated"}, {"ids":[]}, {"related":["2"]}):
            with self.assertRaises(ValueError):
                study.discovery(catalog(), study.keyed([dict(inventory()[0],**edit)]))

    def test_decision_ignores_social_and_rejects_reviewer_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"discovery.json").write_text(json.dumps(catalog()))
            data=dict(candidates=inventory())
            a=study.analyze(root,data)["receipt"]
            self.assertIsNone(a["name"])
            self.assertEqual(a["selection"]["leaders"],["fire","moon"])
            self.assertTrue(all(v["weekly"] is None for v in a["validation"]))
            for name in ("focus","summary","selection","winner"):
                with self.assertRaisesRegex(ValueError,"overrides"):
                    study.analyze(root,{**data,name:"tide"})
            b=study.analyze(root,dict(data,weekly=[week("tide",[0,900]),week("fire",[5,0])]))["receipt"]
            self.assertEqual(a["selection"],b["selection"])
            self.assertEqual(a["digest"],b["digest"])
            self.assertEqual(a["summary"],b["summary"])
            self.assertNotEqual(a["validation"],b["validation"])
            with self.assertRaises(ValueError):
                study.analyze(root, dict(data,weekly=[week("omitted",[0,0])]))

    def test_no_owner_no_leader_and_one_owner_is_enough(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"discovery.json").write_text(json.dumps(catalog()))
            x=study.rank_roblox(root,inventory()[2:])["selection"]
            self.assertEqual((x["leaders"],x["selected"]),([],None))
            y=study.rank_roblox(root,inventory()[1:])["selection"]
            self.assertEqual(y["selected"],"fire")

    def test_weekly_impossible_totals(self):
        with self.assertRaisesRegex(ValueError,"total"):
            study.weekly_metrics([dict(term="x")],[dict(week("x",[2,4]),total=3)])

    def test_inconsistent_page_and_stale_evidence(self):
        page=dict(lead="fire",platform="youtube",rows=1,active=1)
        post=dict(creator="x",term="fire",platform="youtube",url="https://www.youtube.com/shorts/abcdefghijk",
                  date="2026-12-15",status="direct",date_origin="initial")
        end=date(2026,12,16)
        with self.assertRaisesRegex(ValueError,"coverage"):
            study.accounts(dict(pages={1:dict(page,rows=0)},posts=[post]),end)
        with self.assertRaisesRegex(ValueError,"outside"):
            study.accounts(dict(pages={1:page},posts=[dict(post,date="2001-01-01")]),end)

    def test_duplicate_account_missing_creator_shared_owner_and_uncertainty(self):
        def post(n, creator, **kw):
            return dict(term="fire",creator=creator,platform="tiktok",status="direct",date="2026-12-15",date_origin="initial",
                        url=f"https://www.tiktok.com/@test/video/{n}",**kw)
        rows=[post(1,"one",shared_owner="shared"), post(2,"ONE",shared_owner="shared"),
              post(3,None),dict(post(4,"two"),status="uncertain"),
              dict(post(5,"alias",shared_owner="shared"),platform="youtube",
                   url="https://www.youtube.com/shorts/abcdefghijk")]
        pages={p:dict(lead="fire",platform=p,rows=5,active=sum(x["platform"]==p for x in rows))
               for p in study.PLATFORMS}
        data=dict(posts=rows,pages=pages)
        result=study.accounts(data,date(2026,12,16))["fire"]
        self.assertEqual(result["accounts"],1)
        self.assertEqual(result["inclusive"],2)
        self.assertEqual(result["social"],dict(tiktok=1,youtube=1,instagram=0))
        del pages["instagram"]
        result=study.accounts(data,date(2026,12,16))["fire"]
        self.assertIsNone(result["accounts"])
        self.assertIsNone(result["social"]["instagram"])
        with self.assertRaises(ValueError):
            study.accounts(dict(data,posts=rows[:-1]),date(2026,12,16))

    def test_unequal_effort_is_not_ranked_together(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"discovery.json").write_text(json.dumps(catalog()))
            pages = [dict(platform=p,lead=t,active=0,rows=0) for p in study.PLATFORMS for t in ["moon","fire"]]
            pages.append(pages[0])
            review = dict(candidates=inventory(),
                          social={"pages":dict(enumerate(pages))})
            with self.assertRaisesRegex(ValueError, "matching search effort"):
                study.analyze(root,review)
