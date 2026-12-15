"""End-to-end and failure checks with entirely synthetic input."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import desk
from screen import collect as collect_snapshot
import tracker


def fake_collect(history, callback, *, reuse):
    # Exercise the normal parser, snapshot writer and queue builder. The chart
    # deliberately orders its universes differently from their numeric IDs.
    response = {
        "sortId": "top-earning",
        "appliedFilters": "device=all,country=all,age=all",
        "games": [
            dict(universeId=i, rootPlaceId=1000 + i, name=f"Example {i}", genreL1="Example")
            for i in range(50, 0, -1)
        ],
        "fetched": datetime.now(timezone.utc).isoformat(),
        "topicLayoutData": {"infoText": "Synthetic worldwide Top Earning chart"},
    }
    with patch("screen.download", return_value=response):
        return collect_snapshot(history, callback, reuse=reuse)


class WorkflowTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.rid = tracker.create(self.data)
        self.collect = patch("desk.screen.collect", side_effect=fake_collect).start()
        self.addCleanup(patch.stopall)
        desk.collect_run(self.data, self.rid)

    def view(self):
        return tracker.state(self.data, self.rid)["run"]

    def mark(self, key, status="done", **kw):
        if status == "done" and key.startswith("trend."):
            kw.update(source="https://example.com/source", note="Synthetic platform coverage")
        if status == "done" and key in {"subject", "format"}:
            kw.setdefault("note", "unverified")
        if status == "done" and key == "fit":
            kw.setdefault("note", "tool")
        if key == "principles" and status == "done":
            kw["readings"] = [dict(principle="Fixture", criteria="Check", exclusions="None",
                                   alternative="Other", test="Trial", readings=[
                                       dict(reviewer=x, support={}, contrary={}, unknown=list(range(1, 51)))
                                       for x in ("A", "B")])]
        tracker.mark(self.data, self.rid, key, status, **kw)

    def assert_coverage(self, transcripts, covered):
        metrics = self.view()["metrics"]
        self.assertEqual((metrics["transcripts"], metrics["target"]), (transcripts, 150))
        self.assertEqual((metrics["covered"], metrics["references"]), (covered, 50))

    def check_game(self, n, skip=False):
        key = f"g{n}"
        name = f"Worker {n}"
        self.mark(key + ".verify", "running", worker=name)
        self.mark(key + ".verify", worker=name)
        for v in range(1, 4):
            step = key + f".v{v}"
            self.mark(step, "running", worker=name)
            if skip and v == 3:
                self.mark(step, "skipped", worker=name, note="No independent captions after alternatives")
            else:
                self.mark(step, worker=name, note=f"Creator {n}-{v} · {v}d ago · 0:42",
                          source=f"https://youtu.be/abcdefgh{n:02d}{v}?t=42")
        self.mark(key + ".note", worker=name)

    def test_resume_does_not_duplicate_or_replace_data(self):
        rid = tracker.create(self.data)
        self.assertEqual(rid, self.rid)
        selection = desk.collect_run(self.data, rid)
        self.assertEqual(selection["method"], tracker.METHOD)
        self.assertEqual([r["universe"] for r in selection["queue"]], list(range(50, 0, -1)))
        self.assert_coverage(0, 0)
        self.collect.assert_called_once()
        with self.assertRaisesRegex(ValueError, "locked"):
            desk.collect_run(self.data, rid, fresh=True)
        self.assertEqual(self.view()["status"], "waiting")
        self.assertEqual(self.view()["metrics"]["charts"], 1)
        with self.assertRaises(KeyError):
            tracker.read(self.data, "../attack")

    def test_resume_rejects_invalid_top_earning_selection(self):
        original = tracker.read(self.data, self.rid)
        for case in ("missing method", "missing game", "out of order", "swapped universes"):
            with self.subTest(case=case):
                run = deepcopy(original)
                selection = run["queue"]
                games = selection["queue"]
                if case == "missing method":
                    del selection["method"]
                elif case == "missing game":
                    games.pop()
                elif case == "out of order":
                    games.reverse()
                else:
                    games[0]["universe"], games[1]["universe"] = games[1]["universe"], games[0]["universe"]
                tracker.save(self.data, run)
                with self.assertRaises(ValueError):
                    desk.collect_run(self.data, self.rid)
                self.assertEqual(tracker.read(self.data, self.rid), run)
        self.collect.assert_called_once()

    def test_upgrade_reuses_receipts_and_preserves_the_original(self):
        self.check_game(1)
        original = tracker.read(self.data, self.rid)
        del original["workflow"]
        original["finished"] = tracker.now()
        tracker.save(self.data, original)
        rid = tracker.create(self.data)
        self.assertNotEqual(self.rid, rid)
        self.assertEqual(tracker.create(self.data), rid)
        self.assertEqual(tracker.read(self.data, self.rid), original)
        self.assertEqual(desk.collect_run(self.data, rid), original["queue"])
        tasks = tracker.tasks(tracker.read(self.data, rid))
        self.assertEqual(tasks["g1.v3"]["status"], "done")
        for key in ("g1.note", "g2.verify", "trend.instagram", "principles", "proposal"):
            self.assertEqual(tasks[key]["status"], "pending")
        self.collect.assert_called_once()

    def test_cannot_mark_bare_trend_or_principle_done(self):
        with self.assertRaisesRegex(ValueError, "trend source"):
            tracker.mark(self.data, self.rid, "trend.instagram", "done")
        with tracker.edit(self.data, self.rid) as run:
            for task in run["stages"][2]["tasks"]:
                task["status"] = "skipped" if tracker.VIDEO.fullmatch(task["id"]) else "done"
        self.mark("audit")
        with self.assertRaisesRegex(ValueError, "nonempty"):
            tracker.mark(self.data, self.rid, "principles", "done")
        self.mark("principles")
        self.mark("framework")
        self.mark("apply")
        with self.assertRaisesRegex(ValueError, "trend.instagram"):
            self.mark("subject")
        for key in ("trend.roblox", "trend.tiktok", "trend.youtube"):
            self.mark(key)
        self.mark("trend.instagram", "skipped", note="No public evidence")
        with self.assertRaisesRegex(ValueError, "subject"):
            self.mark("format")
        with self.assertRaisesRegex(ValueError, "public source"):
            self.mark("subject", note="verified")
        self.mark("subject", note="verified", source="https://example.com/subject")
        with self.assertRaisesRegex(ValueError, "locked"):
            self.mark("trend.instagram", "running")
        with self.assertRaisesRegex(ValueError, "format"):
            self.mark("fit")
        self.mark("format", note="unverified")
        with self.assertRaisesRegex(ValueError, "fit"):
            self.mark("proposal")
        with self.assertRaisesRegex(ValueError, "verified subject"):
            self.mark("fit", note="counter", source="https://example.com/clip")
        self.mark("fit")
        index = desk.source_index(self.data, self.rid)
        self.assertIn("https://example.com/subject) | done | verified", index)
        self.assertIn("clip structure | done | unverified", index)
        self.assertIn("skipped | No public evidence", index)

    def test_fit_requires_one_supported_decision(self):
        with tracker.edit(self.data, self.rid) as run:
            for task in tracker.tasks(run).values():
                if task["id"] == "subject":
                    break
                task["status"] = "done"
        for key in ("subject", "format"):
            self.mark(key, note="verified", source="https://example.com/" + key)
        with self.assertRaisesRegex(ValueError, "exactly one"):
            self.mark("fit", note="tool and counter")
        for key in ("routing", "counter"):
            with self.assertRaisesRegex(ValueError, "public example"):
                self.mark("fit", note=key)
            self.mark("fit", note=key, source="https://example.com/clip")
            self.assertEqual(tracker.tasks(self.view())["fit"]["note"], key)
            with tracker.edit(self.data, self.rid) as run:
                tracker.tasks(run)["fit"]["status"] = "pending"

    def test_charts_alone_cannot_verify_a_topic_or_format(self):
        with tracker.edit(self.data, self.rid) as run:
            for task in tracker.tasks(run).values():
                if task["id"] == "subject":
                    break
                task["status"] = "skipped" if task["id"].startswith("trend.") else "done"
            tracker.tasks(run)["trend.roblox"]["status"] = "done"
        for key in ("subject", "format"):
            with self.assertRaisesRegex(ValueError, "social evidence"):
                self.mark(key, note="verified", source="https://example.com/chart")
            self.mark(key, note="unverified")

    def test_concurrent_workers_and_complete_run(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(self.check_game, range(1, 51)))
        self.assert_coverage(150, 50)
        index = desk.source_index(self.data, self.rid)
        self.assertIn("50/50 games with three reviews", index)
        self.assertEqual(index.count("youtube.com/watch?v="), 150)
        self.assertIn("abcdefgh503&t=42s", index)
        self.assertEqual(len(self.view()["events"]), 1 + 8 + 50 * 9)
        self.complete()
        view = self.view()
        self.assertEqual((view["status"], view["progress"], view["eta"]), ("done", 100, 0))
        self.assertFalse(view["report"])
        with self.assertRaisesRegex(ValueError, "closed"):
            self.mark("audit")

    def complete(self, report=""):
        for st in self.view()["stages"][3:]:
            for t in st["tasks"]:
                if t["id"] == "report":
                    self.mark("report", "running")
                    self.mark("report", report=report)
                elif t["status"] != "skipped":
                    self.mark(t["id"])

    def test_missing_evidence_and_local_report(self):
        for n in range(1, 51):
            self.check_game(n, skip=(n == 2))
        with self.assertRaisesRegex(ValueError, "locked"):
            self.mark("g2.v3", "running")
        self.complete("Provisional report")
        self.assert_coverage(149, 49)
        index = desk.source_index(self.data, self.rid)
        self.assertIn("skipped No independent captions", index)
        self.assertIn("49/50 games with three reviews", index)
        self.assertEqual(index.count("youtube.com/watch?v="), 149)
        self.assertEqual(self.view()["status"], "partial")
        self.assertLess(self.view()["progress"], 100)
        self.assertTrue(self.view()["report"])
        self.assertEqual((tracker.run_folder(self.data, self.rid) / "report.md").read_text(), "Provisional report")

    def test_errors_and_dependencies(self):
        with self.assertRaisesRegex(ValueError, "Resolve first"):
            self.mark("report", report="")
        with self.assertRaisesRegex(ValueError, "Resolve first"):
            self.mark("g1.v1", "running")
        self.mark("g1.verify")
        note = "Example channel · 2 days ago · 6:40"
        for bad_url in [None, "javascript:alert(1)", "https://example.com/watch?v=abcdefghijk&t=42",
                        "https://youtu.be/abcdefghijk", "https://youtu.be/abcdefghijk?t=invalid"]:
            with self.assertRaises(ValueError):
                self.mark("g1.v1", source=bad_url, note=note)
        source = "https://www.youtube.com/watch?v=abcdefghijk&t=400s"
        with self.assertRaises(ValueError):
            self.mark("g1.v1", source=source)
        self.assert_coverage(0, 0)
        self.mark("g1.v1", source=source, note=note)
        with self.assertRaisesRegex(ValueError, "Same creator"):
            self.mark("g1.v2", source="https://youtu.be/xyzdefghijk?t=15",
                      note="EXAMPLE CHANNEL · 5d ago · 0:15")
        with self.assertRaisesRegex(ValueError, "Already reviewed"):
            self.mark("g1.v2", source="https://youtu.be/abcdefghijk?t=15",
                      note="Other creator · 3 days ago · 0:15")
        self.mark("g1.v2", "failed", note="Captions missing", recovery="Try other sources.")
        self.assertEqual(self.view()["status"], "failed")
        self.mark("g1.v2", "running")
        self.assertEqual(self.view()["status"], "running")
        self.assertFalse(tracker.tasks(self.view())["g1.v2"]["error"])

    def test_ownership_and_overrun(self):
        self.mark("g1.verify", "running", worker="A")
        with self.assertRaisesRegex(ValueError, "assigned"):
            self.mark("g1.verify", "running", worker="B")
        self.mark("g1.verify", "running", worker="B", takeover=True, note="A disconnected")
        with tracker.edit(self.data, self.rid) as run:
            past = datetime.now(timezone.utc) - timedelta(minutes=6)
            tracker.tasks(run)["g1.verify"]["started"] = past.isoformat()
        self.assertIsNone(self.view()["eta"])
        self.mark("g1.verify", worker="B")

    def test_cli_handoff_and_named_report_worker(self):
        def execute(*arguments):
            args = desk.parser().parse_args(["--data-dir", str(self.data), *arguments])
            with patch("builtins.print"):
                desk.execute(args)

        self.mark("g1.verify", "running", worker="Previous")
        execute("mark", self.rid, "g1.verify", "running", "--worker", "Lead",
                "--takeover", "--note", "Previous worker disconnected")
        self.assertEqual(tracker.tasks(self.view())["g1.verify"]["worker"], "Lead")
        for step in list(tracker.tasks(self.view()))[4:]:
            if tracker.VIDEO.fullmatch(step):
                self.mark(step, "skipped", note="No captions in fixture")
            elif step == "report":
                execute("mark", self.rid, step, "running", "--worker", "Lead")
            else:
                self.mark(step, worker="Lead")
        with self.assertRaisesRegex(ValueError, "assigned"):
            execute("finish", self.rid)
        execute("finish", self.rid, "--worker", "Lead")
        self.assert_coverage(0, 0)
        self.assertEqual(self.view()["status"], "partial")
        self.assertLess(self.view()["progress"], 100)
        self.assertTrue(self.view()["finished"])

    def test_collector_failure_then_retry(self):
        other = self.data / "separate"
        rid = tracker.create(other)
        with patch("desk.screen.collect", side_effect=RuntimeError("Network unavailable")):
            with self.assertRaises(RuntimeError):
                desk.collect_run(other, rid)
        state = tracker.state(other, rid)["run"]
        self.assertEqual(state["status"], "failed")
        self.assertIn("--fresh", tracker.tasks(state)["validate"]["recovery"])
        desk.collect_run(other, rid, fresh=True)
        self.assertEqual(tracker.state(other, rid)["run"]["status"], "waiting")
