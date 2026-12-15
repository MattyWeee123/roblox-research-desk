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
        self.assertEqual(len(result["queue"]), 6)
        self.assertEqual(result["queue"][0]["score"], 100)
        for game in result["queue"]:
            self.assertLessEqual(sum(g["genre"] == game["genre"] for g in result["queue"]), 2)
        tasks = [f"chart.{device}.{col}" for device in ("phone", "computer")
                 for col in "EUTRFP"] + ["validate", "compare", "shortlist"]
        self.assertEqual([(e[0], e[1]) for e in self.events],
                         [(task, status) for task in tasks for status in ("running", "done")])
        self.assertEqual(screen.download.call_count, 12)
        self.assertEqual(self.collect(), result)
        self.assertIn("Reused", self.events[1][2])
        self.assertEqual(screen.download.call_count, 12)
        self.assertEqual(self.collect(reuse=False), result)
        self.assertEqual(screen.download.call_count, 24)

    def test_network_failure_is_attributed_and_no_partial_file_remains(self):
        def fail_once(device, sort):
            if device == "computer" and sort == "fun-with-friends":
                raise RuntimeError("simulated outage")
            return response(device, sort)

        screen.download.side_effect = fail_once
        with self.assertRaisesRegex(RuntimeError, "simulated outage"):
            self.collect()
        self.assertEqual(self.events[-1][:2], ("chart.computer.F", "failed"))
        self.assertEqual(list(self.history.iterdir()), [])
        screen.download.side_effect = response
        self.collect()
        self.assertTrue(self.path.exists())

    def test_wrong_filters_promotions_duplicates_and_incomplete_charts_fail(self):
        bad = response("high_end_phone", "top-earning")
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
                self.assertEqual(self.events[-1][:2], ("chart.phone.E", "failed"))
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
        stale["charts"]["computer/E"]["fetched"] = "2026-01-12T10:30:00+00:00"
        self.path.write_text(json.dumps(stale))
        with self.assertRaisesRegex(ValueError, "retrieval times"):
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
        self.assertEqual(result["queue"][0]["previous_positions"]["E"], [50, 50])
        older["charts"]["computer/P"]["definition"] = "Changed"
        prior.write_text(json.dumps(older))
        with self.assertRaisesRegex(ValueError, "definitions changed"):
            self.collect()
        self.assertEqual(self.events[-1][:2], ("compare", "failed"))

    def test_absent_rank_contributes_no_points_and_popularity_unweighted(self):
        self.assertEqual(screen.score({"ranks": {"E": [1, None], "P": [1, 1]}}), 15)
        self.assertEqual(screen.score({"ranks": {"U": [50, 50]}}), 0.5)


if __name__ == "__main__":
    unittest.main()
