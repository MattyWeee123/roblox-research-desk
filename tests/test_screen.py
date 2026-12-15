"""End-to-end chart collection tests with synthetic records only."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import screen


class Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 13, 12, tzinfo=timezone.utc).astimezone(tz)


def response(device, sort):
    return {
        "sortId": sort,
        "appliedFilters": f"device={device},country=all,age=all",
        "games": [
            {"universeId": i, "rootPlaceId": i + 1000, "name": f"Game {i}",
             "genreL1": f"Genre {i % 4}"}
            for i in range(1, 56)
        ],
        "fetched": Clock.now(timezone.utc).isoformat(),
        "topicLayoutData": {"infoText": f"Definition of {sort}"},
    }


class TestCollect(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.history = Path(tmp.name)
        self.path = self.history / "2026-01-13.json"
        self.events = []
        for mocked in (patch.object(screen, "datetime", Clock),
                       patch.object(screen, "download", side_effect=response)):
            mocked.start()
            self.addCleanup(mocked.stop)

    def collect(self, **kw):
        self.events.clear()
        return screen.collect(self.history, lambda *event: self.events.append(event), **kw)

    def test_live_then_reuse_then_refresh(self):
        result = self.collect()
        self.assertEqual(result["unique"], 50)
        self.assertIsNone(result["prior"])
        self.assertEqual(len(result["queue"]), 50)
        self.assertEqual(result["queue"][0]["rank"], 1)
        self.assertEqual([r["universe"] for r in result["queue"]], list(range(1, 51)))
        self.assertEqual(result["queue"][-1]["rank"], 50)
        tasks = ["chart.all.E", "validate", "compare", "shortlist"]
        self.assertEqual([(e[0], e[1]) for e in self.events],
                         [(task, status) for task in tasks for status in ("running", "done")])
        self.assertEqual(screen.download.call_count, 1)
        self.assertEqual(self.collect(), result)
        self.assertIn("Reused", self.events[1][2])
        self.assertEqual(screen.download.call_count, 1)
        self.assertEqual(self.collect(reuse=False), result)
        self.assertEqual(screen.download.call_count, 2)

    def test_network_failure_is_attributed_and_no_partial_file_remains(self):
        def fail_once(device, sort):
            if device == "all" and sort == "top-earning":
                raise RuntimeError("simulated outage")
            return response(device, sort)

        screen.download.side_effect = fail_once
        with self.assertRaisesRegex(RuntimeError, "simulated outage"):
            self.collect()
        self.assertEqual(self.events[-1][:2], ("chart.all.E", "failed"))
        self.assertEqual(list(self.history.iterdir()), [])
        screen.download.side_effect = response
        self.collect()
        self.assertTrue(self.path.exists())

    def test_wrong_filters_promotions_duplicates_and_incomplete_charts_fail(self):
        bad = response("all", "top-earning")
        games = bad["games"]
        for mutation in [
            {"appliedFilters": "country=US,device=high_end_phone,age=all"},
            {"sortId": "top-trending"},
            {"games": games[:49]},
            {"games": [games[0]] + games},
            {"games": [dict(games[0], isSponsored=True)] + games[1:]},
        ]:
            with self.subTest(field=next(iter(mutation))):
                screen.download.side_effect = [dict(bad, **mutation)]
                with self.assertRaises(ValueError):
                    self.collect()
                self.assertEqual(self.events[-1][:2], ("chart.all.E", "failed"))
                self.assertFalse(self.path.exists())

    def test_bad_cache_and_refresh_failure_do_not_overwrite_prior_data(self):
        self.collect()
        before = self.path.read_bytes()
        with patch.object(screen.os, "replace", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                self.collect(reuse=False)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.history.iterdir()), [self.path])
        stale = json.loads(before)
        stale["charts"]["all/E"]["fetched"] = "2026-01-12T10:30:00+00:00"
        self.path.write_text(json.dumps(stale))
        with self.assertRaisesRegex(ValueError, "Unexpected observation date"):
            self.collect()
        self.assertEqual(self.events[-1][:2], ("validate", "failed"))
        self.collect(reuse=False)
        self.assertEqual(self.path.read_bytes(), before)

    def test_only_matching_week_ago_snapshot_used(self):
        self.collect()
        older = json.loads(self.path.read_bytes())
        older["date"] = "2026-01-06"
        for chart in older["charts"].values():
            chart["fetched"] = (Clock.now(timezone.utc) - timedelta(days=7)).isoformat()
            chart["rows"].reverse()
        prior = self.history / "2026-01-06.json"
        prior.write_text(json.dumps(older))
        result = self.collect()
        self.assertEqual(result["prior"], "2026-01-06")
        self.assertEqual(result["queue"][0]["prior_rank"], 50)
        older["charts"]["all/E"]["definition"] = "Changed"
        prior.write_text(json.dumps(older))
        with self.assertRaisesRegex(ValueError, "definitions changed"):
            self.collect()
        self.assertEqual(self.events[-1][:2], ("compare", "failed"))

    def test_earnings_only_no_filter_or_sort(self):
        def reversed_earnings(device, slug):
            self.assertEqual((device, slug), ("all", "top-earning"))
            result = response(device, slug)
            result["games"].reverse()
            for g in result["games"]:
                g["genreL1"] = "Same genre"
            return result
        screen.download.side_effect = reversed_earnings
        q = self.collect()
        self.assertEqual([g["universe"] for g in q["queue"]], list(range(55,5,-1)))
        self.assertTrue(all("score" not in g for g in q["queue"]))
        self.assertEqual(screen.download.call_count, 1)

    def test_context_is_independent(self):
        before = self.collect()
        screen.context("trending")
        self.assertEqual(before, self.collect())
        self.assertEqual(screen.download.call_count, 2)


if __name__ == "__main__":
    unittest.main()
