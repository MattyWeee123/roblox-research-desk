"""End-to-end and failure checks with entirely synthetic input."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import desk
import tracker


def fake_collect(history, callback, *, reuse):
    for stage in tracker.plan()[:2]:
        for t in stage["tasks"]:
            callback(t["id"], "running", "Checking")
            callback(t["id"], "done", "Verified")
    return dict(as_of_ET=tracker.local_day(), unique=225, queue=[
        dict(game=f"Example {i}", role="Example", url=f"https://example.com/{i}") for i in range(6)])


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
        tracker.mark(self.data, self.rid, key, status, **kw)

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
                self.mark(step, worker=name, source=f"https://youtu.be/abcdefghi{n}{v}?t=42")
        self.mark(key + ".note", worker=name)

    def test_resume_does_not_duplicate_or_replace_data(self):
        rid = tracker.create(self.data)
        self.assertEqual(rid, self.rid)
        desk.collect_run(self.data, rid)
        self.collect.assert_called_once()
        with self.assertRaisesRegex(ValueError, "locked"):
            desk.collect_run(self.data, rid, fresh=True)
        self.assertEqual(self.view()["status"], "waiting")
        self.assertEqual(self.view()["metrics"]["charts"], 12)
        with self.assertRaises(KeyError):
            tracker.read(self.data, "../attack")

    def test_concurrent_workers_and_complete_run(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(self.check_game, range(1, 7)))
        self.assertEqual(self.view()["metrics"]["transcripts"], 18)
        self.assertEqual(len(self.view()["events"]), 1 + 30 + 6 * 9)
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
        self.mark("trend.tiktok", "skipped", note="No dated sources")
        for n in range(1, 7):
            self.check_game(n, skip=(n == 2))
        with self.assertRaisesRegex(ValueError, "locked"):
            self.mark("g2.v3", "running")
        self.complete("Provisional report")
        self.assertEqual(self.view()["metrics"]["transcripts"], 17)
        self.assertEqual(self.view()["status"], "partial")
        self.assertEqual(self.view()["progress"], 100)
        self.assertTrue(self.view()["report"])
        self.assertEqual((tracker.run_folder(self.data, self.rid) / "report.md").read_text(), "Provisional report")

    def test_errors_and_dependencies(self):
        with self.assertRaisesRegex(ValueError, "Resolve first"):
            self.mark("report", report="")
        with self.assertRaisesRegex(ValueError, "Resolve first"):
            self.mark("g1.v1", "running")
        self.mark("g1.verify")
        for bad_url in [None, "javascript:alert(1)", "https://example.com/watch?v=abcdefghijk"]:
            with self.assertRaises(ValueError):
                self.mark("g1.v1", source=bad_url)
        self.mark("g1.v1", source="https://www.youtube.com/watch?v=abcdefghijk&t=400s")
        with self.assertRaisesRegex(ValueError, "Already reviewed"):
            self.mark("g1.v2", source="https://youtu.be/abcdefghijk?t=15")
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
        for step in list(tracker.tasks(self.view()))[15:]:
            if tracker.VIDEO.fullmatch(step):
                self.mark(step, "skipped", note="No captions in fixture")
            elif step == "report":
                execute("mark", self.rid, step, "running", "--worker", "Lead")
            else:
                self.mark(step, worker="Lead")
        with self.assertRaisesRegex(ValueError, "assigned"):
            execute("finish", self.rid)
        execute("finish", self.rid, "--worker", "Lead")
        self.assertEqual(self.view()["status"], "partial")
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
