"""Offline pipeline integration tests. Synthetic data only."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import roblox_trends as runner
import culture
import tracker


class FlowTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.rid = tracker.create(self.data)
        self.root = tracker.run_folder(self.data,self.rid) / "roblox"
        with tracker.edit(self.data,self.rid) as run:
            run["queue"] = {"synthetic":True}

    def test_scan_and_search_activity_bound_to_sources(self):
        saved = {"5":dict(id="5",place=55,name="Glass Moon",description="Win a round",
                          url="https://www.roblox.com/games/55",owner="Group:9",playing=7)}
        chart = {"5":dict(place=55,title="Glass Moon",ranks={"top-trending":1})}
        market = dict(items=[dict(id=42,name="Glass Moon Step")])
        with patch.object(runner.rb,"charts",return_value=[]), \
             patch.object(runner.rb,"index",return_value=(chart,[{"slug":"top-trending"}])), \
             patch.object(runner.rb,"emotes",return_value=market), \
             patch.object(runner.rb,"game_details",return_value=[]), \
             patch.object(runner.rb,"join",return_value=saved):
            runner.run(self.rid,"scan",data=self.data)
        with patch.object(runner.rb,"targeted",return_value=dict(term="glass moon",games=saved)) as query:
            with self.assertRaisesRegex(ValueError,"observed wording"):
                runner.run(self.rid,"search",terms=["made up"],data=self.data)
            query.assert_not_called()
            runner.run(self.rid,"search",terms=["Glass Moon"],data=self.data)
        run=tracker.read(self.data,self.rid)
        self.assertEqual(run["roblox_sources"],{"glass moon":["https://www.roblox.com/games/55"]})
        with patch.object(runner.activity,"history",return_value={"daily":{"2026-01-01":None}}) as source, \
             patch.object(runner.activity,"weekly_activity",return_value={"change_pct":None}) as weekly, \
             patch.object(runner.time,"sleep"):
            with self.assertRaisesRegex(ValueError,"universe IDs"):
                runner.run(self.rid,"activity",ids=["56"],data=self.data)
            source.assert_not_called()
            runner.run(self.rid,"activity",ids=["5"],data=self.data)
            self.assertEqual(weekly.call_args.args[0],55)
            self.assertIsNone(json.loads((self.root/"weekly_activity.json").read_text())["5"]["change_pct"])
            self.assertEqual(tracker.tasks(tracker.read(self.data,self.rid))["trend.activity"]["status"],"skipped")

    def test_no_prepaid_charges_before_roblox(self):
        with patch.object(culture,"ROOT",self.data),patch.object(culture.virlo_access,"credential") as key:
            for stage in ("culture","check1"):
                with self.assertRaises(ValueError):
                    culture.live_key(self.rid,stage,1)
            key.assert_not_called()

    @patch.object(runner.time, "sleep")
    def test_single_source_queries_are_bound_to_raw_records(self, sleep):
        game = dict(id="5", place=55, name="Sky dome", chart_title="Blue skies",
                    description="Our new moon has seven little silvery rings today",
                    url="https://www.roblox.com/games/55", owner="Group:9", playing=0)
        data = dict(games={"5":game}, emotes=dict(items=[dict(id=42, name="Octopus shuffle")]))
        tracker.mark(self.data, self.rid, "trend.scan", "done", source=runner.LINKS["scan"], note="Synthetic scan")
        runner.save(self.root / "discovery.json", data)
        result = runner.rb.compare(data)
        runner.save(self.root / "phrases.json", result)
        terms = ["Sky", "blue skies", "moon has seven little silvery rings", "octopus shuffle"]
        with patch.object(runner.rb, "targeted", side_effect=lambda t: dict(term=t, games={})) as query:
            with self.assertRaisesRegex(ValueError, "observed wording"):
                runner.run(self.rid, "search", terms=terms + ["invented"], data=self.data)
            query.assert_not_called()
            runner.run(self.rid, "search", terms=terms, data=self.data)
            self.assertEqual(query.call_count, len(terms))
        found = runner.read(self.root / "search.json")
        sources = tracker.read(self.data, self.rid)["roblox_sources"]
        self.assertEqual(sources["sky"], [game["url"]])
        self.assertEqual(sources[terms[2]], [game["url"]])
        self.assertEqual(sources[terms[3]], ["https://www.roblox.com/catalog/42"])
        self.assertEqual(found[terms[2]]["observed"]["descriptions"], ["5"])
        self.assertEqual(found[terms[3]]["discovery"], {})
        self.assertEqual(found[terms[3]]["matched"], 0)
        with patch.object(runner.activity, "history") as history, self.assertRaisesRegex(ValueError, "universe IDs"):
            runner.histories(self.root, lambda x: None, ["42"])
        history.assert_not_called()
        result["observed_terms"]["invented"] = dict(titles=["5"])
        runner.save(self.root / "phrases.json", result)
        with patch.object(runner.rb, "targeted") as query, self.assertRaisesRegex(ValueError, "disagrees"):
            runner.search(self.root, lambda x: None, ["invented"])
        query.assert_not_called()
        # An archived index never prevents discovery from the original complete records.
        runner.save(self.root / "phrases.json", {"repeated_titles":[]})
        self.assertEqual(runner.rb.references(data, {"repeated_titles":[]}, ["Sky"])["sky"]["titles"], ["5"])

    def test_a_partial_cache_cannot_satisfy_an_uncapped_scan(self):
        runner.save(self.root / "charts.json", dict(games={}, receipts=[]))
        market = dict(items=[dict(id=5, name="Dance")], pages=1, hasMore=True)
        runner.save(self.root / "market.json", market)
        with patch.object(runner.rb, "emotes", return_value=dict(market, pages=7, hasMore=False)) as fetch:
            note = runner.collect(self.root, lambda x: None, pages=1)
            self.assertIn("More Marketplace pages", note)
            fetch.assert_not_called()
            note = runner.collect(self.root, lambda x: None)
            self.assertIn("Marketplace exhausted", note)
            fetch.assert_called_once_with(None)
            self.assertFalse(runner.read(self.root / "phrases.json")["marketplace_has_more"])
