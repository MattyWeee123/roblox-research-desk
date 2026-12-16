"""End-to-end and failure checks with entirely synthetic input."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import desk
import format_evidence
from screen import collect as collect_snapshot
import tracker


TIKTOK = "https://www.tiktok.com/@test1/video/1"
REEL = "https://www.instagram.com/reel/Independent06"
SHORT = "https://www.youtube.com/shorts/abcdefghijk"
WATCH = "https://www.youtube.com/watch?v=abcdefghijk"
GAME = "https://www.roblox.com/games/101"
ROBLOX = {"trend.scan": "https://www.roblox.com/charts",
          "trend.search": "https://www.roblox.com/discover",
          "trend.activity": "https://statroblox.com/ai"}
SOCIAL = ("trend.topics", "trend.formats", "trend.tiktok", "trend.instagram", "trend.youtube")
TRENDS = (*ROBLOX, *SOCIAL)


def example_review(verified=False):
    clips = []
    if verified:
        for n in (1, 2):
            def post(m):
                return dict(url=f"https://www.tiktok.com/@test{n}/video/{n}{m}", creator=f"test{n}",
                            organic=True, age_hours=24, similar_length=True, views=m*100)
            clips.append(dict(post(3), date=tracker.local_day(), matches=True, original=True, roblox=True,
                              filter="exact", controls=[post(1), post(2)]))
    return dict(name="Example", as_of=tracker.local_day(), source="https://www.tiktok.com/@test1/video/13",
                constant="Unchanged", swap="Variable", hook="Scene", action="Input", payoff="Result",
                creators_7d=12, creators_prev_7d=5, clips=clips)


def sample_inventory():
    return [dict(term="example theme", ids=["101"], kind="object", note="Literal")]


def example_subject():
    return {}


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
        import json
        folder = tracker.run_folder(self.data, self.rid) / "roblox"
        folder.mkdir(exist_ok=True)
        fixture = dict(games={"101": dict(url=GAME, name="Example theme", owner="one", playing=0,
                                           ranks={"top-trending":9})}, emotes={"items":[]})
        (folder / "discovery.json").write_text(json.dumps(fixture))

    def view(self):
        return tracker.state(self.data, self.rid)["run"]

    def mark(self, key, status="done", **kw):
        if status == "done" and key.endswith(".note"):
            kw.setdefault("note", f"Play {key} → reward → saved → replay")
        if status == "done" and key.startswith("trend."):
            kw.setdefault("source", {**ROBLOX, "trend.instagram": REEL, "trend.youtube": SHORT}.get(key, TIKTOK))
            kw.setdefault("note", "Synthetic platform coverage")
        if status == "done" and key in {"subject", "format"}:
            if key == "subject" and "note" not in kw:
                kw.setdefault("subject_review", example_subject())
            kw.setdefault("note", "unverified")
        if status == "done" and key == "format" and tracker.tasks(self.view())["trend.formats"]["status"] == "done":
            kw.setdefault("format_review", example_review())
        if status == "done" and key == "fit":
            kw.setdefault("note", "tool")
        if key == "principles" and status == "done":
            kw["readings"] = [dict(principle="Fixture", criteria="Check", exclusions="None",
                                   alternative="Other", test="Trial", readings=[
                                       dict(reviewer=x, support={}, contrary={}, unknown=list(range(1, 51)))
                                       for x in ("A", "B")])]
        tracker.mark(self.data, self.rid, key, status, **kw)
        if key == "trend.search" and status == "done":
            with tracker.edit(self.data, self.rid) as run:
                run["roblox_sources"] = {"example theme": [GAME]}
            tracker.lock_ranking(self.data, self.rid, sample_inventory())

    def roblox_checks(self):
        for key in ROBLOX:
            self.mark(key)

    def earlier_workflow(self, version):
        run = tracker.read(self.data, self.rid)
        run["workflow"] = "manual-culture-v" + str(version)
        tasks = run["stages"][3]["tasks"]
        tasks[:] = [task for task in tasks if task["id"] not in ROBLOX]
        return run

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

    def test_previous_six_task_stage_keeps_its_eta_and_history(self):
        from plan import task
        current = self.view()["stages"][3]
        self.assertEqual(current["eta"], 240 + 60 + 30 + 100 + 140 + 120)
        old = self.earlier_workflow(7)
        trends = old["stages"][3]["tasks"]
        trends[0], trends[1] = trends[1], trends[0]
        tracker.tasks(old)["trend.youtube"]["estimate"] = 220
        trends.append(task("trend.roblox", "History", "Past chart context", 65))
        old["finished"] = tracker.now()
        tracker.save(self.data, old)
        self.assertEqual(self.view()["stages"][3]["eta"], 140 + 100 + 220)
        self.assertEqual(tracker.prerequisites(old, "trend.topics"), ["trend.formats"])
        self.assertEqual(tracker.prerequisites(old, "trend.roblox"), [])
        self.assertIn("History", desk.source_index(self.data, self.rid))
        fresh = tracker.read(self.data, tracker.create(self.data))
        self.assertEqual(tracker.tasks(fresh)["trend.youtube"]["estimate"], 120)
        self.assertNotIn("trend.roblox", tracker.tasks(fresh))
        self.assertEqual(tracker.read(self.data, self.rid), old)

    def test_v8_history_keeps_two_feeds_and_opens_fresh_shorts_check(self):
        previous = self.earlier_workflow(8)
        previous["stages"][3]["tasks"].remove(tracker.tasks(previous)["trend.youtube"])
        tracker.save(self.data, previous)
        with self.assertRaisesRegex(ValueError, "TikTok"):
            self.mark("trend.topics", source=SHORT)
        previous["finished"] = tracker.now()
        tracker.save(self.data, previous)
        self.assertNotIn("trend.youtube", tracker.prerequisites(previous, "format"))
        self.assertEqual(self.view()["stages"][3]["eta"], 140 + 100 + 120)
        self.assertNotIn("YouTube Shorts", desk.source_index(self.data, self.rid))
        fresh = tracker.read(self.data, tracker.create(self.data))
        self.assertEqual(fresh["workflow"], tracker.WORKFLOW)
        self.assertEqual(tracker.tasks(fresh)["trend.youtube"]["status"], "pending")
        self.assertEqual(tracker.read(self.data, self.rid), previous)

    def test_v9_receipts_stay_separate_from_new_roblox_checks(self):
        previous = self.earlier_workflow(9)
        tracker.save(self.data, previous)
        self.assertEqual(tracker.prerequisites(previous, "trend.topics"), [])
        self.mark("trend.topics", source=SHORT)
        previous = tracker.read(self.data, self.rid)
        previous["finished"] = tracker.now()
        tracker.save(self.data, previous)
        fresh = tracker.read(self.data, tracker.create(self.data))
        self.assertEqual(fresh["workflow"], tracker.WORKFLOW)
        for key in TRENDS:
            self.assertEqual(tracker.tasks(fresh)[key]["status"], "pending")
        self.assertEqual(tracker.read(self.data, self.rid), previous)

    def test_roblox_steps_require_collector_sources_and_precede_social_review(self):
        for key in ROBLOX:
            with self.assertRaisesRegex(ValueError, key):
                self.mark("trend.topics", "running")
            with self.assertRaisesRegex(ValueError, "Roblox collector"):
                self.mark(key, source=TIKTOK)
            self.mark(key)
        self.mark("trend.topics", source=SHORT)

    def test_only_tiktok_reels_and_shorts_count_as_platform_receipts(self):
        self.roblox_checks()
        for source in (WATCH, "https://youtu.be/abcdefghijk", "https://www.youtube.com/shorts/short",
                       "https://www.instagram.com/p/Example", "https://example.org/subject"):
            with self.assertRaisesRegex(ValueError, "TikTok"):
                self.mark("trend.topics", source=source)
        self.mark("trend.topics", source="https://virlo.ai/data/trending-hashtags")
        self.mark("trend.formats", source=REEL)
        for key, source in (("trend.tiktok", REEL), ("trend.instagram", TIKTOK),
                            ("trend.youtube", WATCH), ("trend.youtube", REEL), ("trend.tiktok", SHORT),
                            ("trend.instagram", "https://virlo.ai/data/best-hashtags-for-instagram")):
            with self.assertRaisesRegex(ValueError, "platform"):
                self.mark(key, source=source)
        self.mark("trend.tiktok")
        self.mark("trend.instagram", "skipped", note="No public evidence")
        self.mark("trend.youtube")
        index = desk.source_index(self.data, self.rid)
        self.assertIn("skipped | No public evidence", index)
        self.assertIn("[YouTube Shorts](" + SHORT + ") | done", index)
        with tracker.edit(self.data, self.rid) as run:
            for step in run["stages"][2]["tasks"]:
                step["status"] = "skipped" if tracker.VIDEO.fullmatch(step["id"]) else "done"
        for key in ("audit", "principles", "framework", "format", "subject"):
            self.mark(key)
        self.assertEqual(tracker.tasks(self.view())["subject"]["note"], "ranked")
        with self.assertRaisesRegex(ValueError, "locked"):
            self.mark("trend.instagram", "running")

    def test_cannot_mark_bare_trend_or_principle_done(self):
        self.roblox_checks()
        with self.assertRaisesRegex(ValueError, "trend source"):
            tracker.mark(self.data, self.rid, "trend.topics", "done")
        with tracker.edit(self.data, self.rid) as run:
            for task in run["stages"][2]["tasks"]:
                task["status"] = "skipped" if tracker.VIDEO.fullmatch(task["id"]) else "done"
        self.mark("audit")
        with self.assertRaisesRegex(ValueError, "nonempty"):
            tracker.mark(self.data, self.rid, "principles", "done")
        self.mark("principles")
        self.mark("framework")
        with self.assertRaisesRegex(ValueError, "format"):
            self.mark("apply")
        with self.assertRaisesRegex(ValueError, "trend.instagram"):
            self.mark("format")
        for key in SOCIAL:
            self.mark(key)
        with self.assertRaisesRegex(ValueError, "format"):
            self.mark("subject")
        with self.assertRaisesRegex(ValueError, "desk.py format"):
            tracker.mark(self.data, self.rid, "format", "done", note="verified", source="https://example.com")
        self.mark("format", note="unverified")
        with self.assertRaisesRegex(ValueError, "public source"):
            self.mark("subject", note="verified")
        with self.assertRaisesRegex(ValueError, "desk.py subject"):
            self.mark("subject", note="verified", source="https://example.com/subject")
        self.mark("subject", subject_review=example_subject())
        with self.assertRaisesRegex(ValueError, "apply"):
            self.mark("fit")
        self.mark("apply")
        with self.assertRaisesRegex(ValueError, "fit"):
            self.mark("proposal")
        with self.assertRaisesRegex(ValueError, "subject comparison"):
            self.mark("fit", note="counter", source="https://example.com/clip")
        self.mark("fit")
        index = desk.source_index(self.data, self.rid)
        self.assertIn(") | done | ranked", index)
        self.assertIn("clip structure](" + example_review()["source"] + ") | done | unverified", index)
        self.assertIn("1 subjects", index)
        self.assertIn(REEL, index)

    def test_independent_short_can_confirm_reuse_while_reels_are_missing(self):
        self.roblox_checks()
        with tracker.edit(self.data, self.rid) as run:
            for step in run["stages"][2]["tasks"]:
                step["status"] = "skipped" if tracker.VIDEO.fullmatch(step["id"]) else "done"
        self.mark("trend.topics", source=SHORT)
        self.mark("trend.formats", source=SHORT)
        self.mark("trend.tiktok")
        self.mark("trend.instagram", "skipped", note="Reels unavailable")
        for step in ("audit", "principles", "framework"):
            self.mark(step)
        with self.assertRaisesRegex(ValueError, "trend.youtube"):
            self.mark("format")
        self.mark("trend.youtube")
        self.mark("format", format_review=dict(example_review(), source=SHORT))
        review = example_subject()
        self.mark("subject", subject_review=review)
        self.assertEqual(tracker.tasks(self.view())["subject"]["note"], "ranked")
        index = desk.source_index(self.data, self.rid)
        self.assertIn(SHORT, index)
        self.assertIn("Reels unavailable", index)

    def test_fit_requires_one_supported_decision(self):
        self.roblox_checks()
        with tracker.edit(self.data, self.rid) as run:
            run["roblox_sources"] = {"example theme": [GAME]}
            for task in tracker.tasks(run).values():
                if task["id"] == "format":
                    break
                task["status"] = "done"
        self.mark("format", format_review=example_review(verified=True))
        self.mark("subject", subject_review=example_subject())
        self.mark("apply")
        with self.assertRaisesRegex(ValueError, "exactly one"):
            self.mark("fit", note="tool and counter")
        for key in ("routing", "counter"):
            with self.assertRaisesRegex(ValueError, "public example"):
                self.mark("fit", note=key)
            self.mark("fit", note=key, source="https://example.com/clip")
            self.assertEqual(tracker.tasks(self.view())["fit"]["note"], key)
            with tracker.edit(self.data, self.rid) as run:
                tracker.tasks(run)["fit"]["status"] = "pending"

    def test_format_without_topic_and_private_mapping(self):
        import io, json
        with tracker.edit(self.data, self.rid) as run:
            for task in tracker.tasks(run).values():
                if task["id"] == "format":
                    break
                task["status"] = "skipped" if tracker.VIDEO.fullmatch(task["id"]) else "done"
        self.mark("format", "running", worker="Lead")
        review = example_review(verified=True)
        review["action"] = "Internal idea kept out of history"
        args = ["--data-dir", str(self.data), "format", self.rid, "--worker", "Lead"]
        for preview in (True, False):
            with patch("sys.stdin", io.StringIO(json.dumps(review))), patch("builtins.print") as output:
                desk.execute(desk.parser().parse_args(args + (["--preview"] if preview else [])))
                result = json.loads(output.call_args.args[0])
                self.assertEqual(result["status"], "verified")
                self.assertEqual(result["examples"][0]["ratio"], 2)
                task = tracker.tasks(self.view())["format"]
                self.assertEqual(task["status"], "running" if preview else "done")
        self.assertEqual(task["receipt"]["above_baseline"], 2)
        self.mark("subject", note="unverified")
        self.assertEqual(self.view()["decision"], "hold")
        for step in ("apply", "fit", "proposal", "evaluation"):
            self.assertEqual(tracker.tasks(self.view())[step]["status"], "skipped")
            with self.assertRaisesRegex(ValueError, "No subject comparison"):
                self.mark(step, "running")
        self.mark("report", "running")
        self.mark("report", report="")
        self.assertTrue(self.view()["finished"])
        self.assertNotIn(review["action"], str(self.view()))
        index = desk.source_index(self.data, self.rid)
        self.assertIn("No game recommendation", index)
        self.assertIn("2/2 clips above baseline", index)
        self.assertIn(review["clips"][0]["url"], index)

    def test_unverified_format_and_conservative_controls(self):
        for key in TRENDS:
            self.mark(key)
        run = self.view()
        for edit in ({"creator":"@Test1"}, {"organic":False}, {"original":False}, {"roblox":False},
                     {"filter":"widened"}, {"filter":"unverifiable"}, {"matches":False}, {"age_hours":22},
                     {"views":120}, {"controls":[]}, {"date":"2020-02-01"},
                     {"url":"https://www.tiktok.com/@test1/video/199"}):
            with self.subTest(edit=edit):
                review = example_review(True)
                review["clips"][1].update(edit)
                self.assertEqual(format_evidence.analyze(run, review)["status"], "unverified")
        for edit in ({"creator":"other"}, {"organic":False}, {"similar_length":False},
                     {"url":"https://www.tiktok.com/@unrelated/video/110"},
                     {"url":"https://youtube.com/shorts/abcdefghijk"}, {"views":0}):
            review = example_review(True)
            for control in review["clips"][1]["controls"]:
                control.update(edit)
            self.assertEqual(format_evidence.analyze(run, review)["status"], "unverified")
        review = example_review(True)
        review["clips"][0]["url"] = WATCH
        with self.assertRaises(ValueError):
            format_evidence.analyze(run, review)
        review["clips"][0]["url"] = SHORT
        for i, control in enumerate(review["clips"][0]["controls"]):
            control["url"] = f"https://www.youtube.com/shorts/controlabc{i}"
        self.assertEqual(format_evidence.analyze(run, review)["status"], "verified")
        for edit in ({"creators_prev_7d":12}, {"creators_7d":None}, {"as_of":"2021-05-05"}):
            test = dict(example_review(True), **edit)
            self.assertEqual(format_evidence.analyze(run, test)["status"], "unverified")
        with self.assertRaisesRegex(ValueError, "payoff"):
            format_evidence.analyze(run, dict(example_review(True), payoff=""))

    def test_format_search_order_and_missing_data(self):
        self.roblox_checks()
        with self.assertRaisesRegex(ValueError, "trend.topics"):
            self.mark("trend.formats", "running")
        self.mark("trend.topics", "skipped", note="No current topic")
        with self.assertRaisesRegex(ValueError, "trend.formats"):
            self.mark("trend.tiktok", "running")
        self.mark("trend.formats", "skipped", note="No format in available clips")
        self.mark("trend.tiktok")
        with self.assertRaisesRegex(ValueError, "locked"):
            self.mark("trend.formats", "running")

    def test_charts_alone_cannot_verify_a_topic_or_format(self):
        with tracker.edit(self.data, self.rid) as run:
            for task in tracker.tasks(run).values():
                if task["id"] == "format":
                    break
                task["status"] = "skipped" if task["id"].startswith("trend.") else "done"
            tracker.tasks(run)["trend.topics"]["status"] = "done"
        for key in ("format", "subject"):
            with self.assertRaisesRegex(ValueError, "desk.py (format|subject)|social evidence"):
                self.mark(key, note="verified", source="https://example.com/chart")
            self.mark(key, note="unverified")

    def test_subject_preview_and_comparison(self):
        self.roblox_checks()
        import io, json
        with tracker.edit(self.data, self.rid) as run:
            run["roblox_sources"] = {"example theme": [GAME]}
            for task in tracker.tasks(run).values():
                if task["id"] == "format":
                    break
                task["status"] = "skipped" if tracker.VIDEO.fullmatch(task["id"]) else "done"
        self.mark("format", format_review=example_review(True))
        self.mark("subject", "running")
        review = example_subject()
        args = ["--data-dir", str(self.data), "subject", self.rid]
        for preview in (True, False):
            with patch("sys.stdin", io.StringIO(json.dumps(review))), patch("builtins.print") as output:
                desk.execute(desk.parser().parse_args(args + (["--preview"] if preview else [])))
                result = json.loads(output.call_args.args[0])
            self.assertEqual(result["status"], "ranked")
            self.assertEqual(tracker.tasks(self.view())["subject"]["status"], "running" if preview else "done")
        self.assertNotEqual(self.view().get("decision"), "hold")
        receipt = tracker.tasks(self.view())["subject"]["receipt"]
        self.assertEqual(receipt["ranking"][0]["owners"], 1)
        self.assertIn("example theme led", desk.source_index(self.data, self.rid))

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
        self.assertTrue(view["report"])
        with self.assertRaisesRegex(ValueError, "closed"):
            self.mark("audit")

        closed = tracker.read(self.data, self.rid)
        rid = tracker.create(self.data)
        self.assertNotEqual(self.rid, rid)
        self.assertEqual(tracker.create(self.data), rid)
        fresh = tracker.read(self.data, rid)
        self.assertEqual(fresh["parent"], self.rid)
        self.assertIsNone(fresh["finished"])
        self.assertNotIn("decision", fresh)
        self.assertNotIn("roblox_sources", fresh)
        self.assertEqual(tracker.read(self.data, self.rid), closed)
        tasks = tracker.tasks(fresh)
        for name in ("g1.note", "g50.v3", "principles", "framework"):
            self.assertEqual(tasks[name]["status"], "done")
        for name in (*TRENDS, "format", "subject", "proposal", "report"):
            self.assertEqual(tasks[name]["status"], "pending")
            self.assertFalse(tasks[name].get("receipt"))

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
        self.assertEqual((tracker.run_folder(self.data, self.rid) / "analyst-notes.md").read_text(), "Provisional report")
        self.assertNotIn("Provisional report",(tracker.run_folder(self.data, self.rid) / "report.md").read_text())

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


class DecisionIntegrityTests(TestCase):
    """Exercise the same CLI and write locks as the workflow, without external calls."""
    def setUp(self):
        import json
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data=Path(tmp.name)
        self.rid=tracker.create(self.data)
        with patch("desk.screen.collect",side_effect=fake_collect):
            desk.collect_run(self.data,self.rid)
        self.root=tracker.run_folder(self.data,self.rid)
        (self.root/"roblox").mkdir(exist_ok=True)
        self.source=self.root/"roblox"/"discovery.json"
        self.games={"101":dict(id="101",url=GAME,name="Example theme",owner="one",playing=1,
                               ranks={"top-trending":9,"up-and-coming":2})}
        self.source.write_text(json.dumps(dict(games=self.games,emotes={"items":[]},
                                              charts=[dict(at="2026-12-16T00:30:00+00:00")])))
        with tracker.edit(self.data,self.rid) as run:
            for task in tracker.tasks(run).values():
                if task["id"]=="trend.topics":
                    break
                task["status"]="skipped" if tracker.VIDEO.fullmatch(task["id"]) else "done"

    def save(self, key, **kw):
        return tracker.mark(self.data,self.rid,key,"done",**kw)

    def prime(self):
        with tracker.edit(self.data,self.rid) as run:
            for task in tracker.tasks(run).values():
                if task["id"]=="subject":
                    break
                task["status"]="skipped" if tracker.VIDEO.fullmatch(task["id"]) else "done"

    def test_lock_required_and_paid_call_blocked_before_credentials(self):
        import culture
        with self.assertRaisesRegex(ValueError,"rank"):
            tracker.mark(self.data,self.rid,"trend.topics","running")
        with tracker.edit(self.data,self.rid) as run:
            tracker.tasks(run)["trend.topics"]["status"]="running"
        with patch.object(culture,"ROOT",self.data), patch("culture.virlo_access.credential") as key:
            with self.assertRaisesRegex(ValueError,"rank"):
                culture.live_key(self.rid,"check2",1)
            key.assert_not_called()
        with self.assertRaisesRegex(ValueError,"backdate"):
            tracker.lock_ranking(self.data,self.rid,sample_inventory())

    def test_tie_is_preserved_and_cannot_be_overridden_in_report(self):
        import io,json
        rows=sample_inventory()+[dict(term="theme",ids=["101"],kind="object",note="Literal")]
        args=["--data-dir",str(self.data),"rank",self.rid]
        for preview in (True,False):
            with patch("sys.stdin",io.StringIO(json.dumps(rows))), patch("builtins.print") as log:
                desk.execute(desk.parser().parse_args(args+(["--preview"] if preview else [])))
                self.assertIsNone(json.loads(log.call_args.args[0])["selection"]["selected"])
                self.assertEqual("roblox_lock" in tracker.read(self.data,self.rid),not preview)
        with self.assertRaisesRegex(ValueError,"existing"):
            tracker.lock_ranking(self.data,self.rid,sample_inventory())
        self.prime()
        with self.assertRaisesRegex(ValueError,"locked"):
            self.save("subject",subject_review={"candidates":sample_inventory()})
        with self.assertRaisesRegex(ValueError,"overrides"):
            self.save("subject",subject_review={"focus":"theme"})
        result=self.save("subject",subject_review={})
        self.assertIsNone(result["receipt"]["name"])
        self.assertEqual(tracker.read(self.data,self.rid)["decision"],"hold")
        with self.assertRaisesRegex(ValueError,"No subject comparison"):
            self.save("proposal",note="Manual override")
        self.save("report",report="# Pick another subject")
        report=(self.root/"report.md").read_text()
        self.assertIn("tied for first",report)
        self.assertNotIn("Pick another",report)
        self.assertTrue((self.root/"analyst-notes.md").is_file())

    def test_changed_source_or_receipt_blocks_finalization(self):
        import json
        tracker.lock_ranking(self.data,self.rid,sample_inventory())
        original=self.source.read_text()
        self.source.write_text(json.dumps(dict(games={},emotes={"items":[]})))
        with self.assertRaises(ValueError):
            tracker.verify_lock(self.data,tracker.read(self.data,self.rid))
        self.source.write_text(original)
        self.prime()
        self.save("subject",subject_review={})
        self.save("apply")
        self.save("fit",note="tool")
        self.save("proposal")
        self.save("evaluation")
        with tracker.edit(self.data,self.rid) as run:
            tracker.tasks(run)["subject"]["receipt"]["summary"]="Override"
        with self.assertRaisesRegex(ValueError,"replay"):
            self.save("report",report="")
        self.assertFalse((self.root/"report.md").exists())

    def test_unreviewed_literal_is_flagged_before_lock(self):
        import json
        doc=json.loads(self.source.read_text())
        doc["games"]["102"]=dict(self.games["101"],id="102",owner="other")
        self.source.write_text(json.dumps(doc))
        rows=sample_inventory()
        with self.assertRaisesRegex(ValueError,"literal"):
            tracker.lock_ranking(self.data,self.rid,rows)
        rows[0]["related"]=["102"]
        result=tracker.lock_ranking(self.data,self.rid,rows)
        self.assertEqual(result["selection"]["owners"],1)

    def test_provider_receipts_checked_and_recovery_traced(self):
        import culture,weekly_topics
        tracker.lock_ranking(self.data,self.rid,sample_inventory())
        self.prime()
        with patch.object(culture,"ROOT",self.data):
            culture.save_search(self.rid,1,"youtube","example theme",[{"url":SHORT}])
            culture.save_search(self.rid,2,"youtube","variant",[{"url":SHORT,"published_at":"2026-12-15T02:00:00Z"}])
        post=dict(page="1",term="example theme",url=SHORT,creator="test",platform="youtube",
                  status="direct",date="2026-12-15",date_origin="supplemental",date_step="2")
        page=dict(lead="example theme",platform="youtube",rows=1,active=1)
        review=dict(social=dict(posts=[post],pages={"1":page}))
        run=tracker.read(self.data,self.rid)
        tracker.check_subject(self.data,run,review)
        post["date_origin"]="initial"
        with self.assertRaisesRegex(ValueError,"Recovered"):
            tracker.check_subject(self.data,run,review)
        post["date_origin"]="supplemental"
        body=weekly_topics.query("example theme")
        raw=dict(total=3,not_applied=[],applied=["tiktok","about: example theme"],
                 overview={"posted_by_week":[dict(week_start=w,videos=v)for w,v in
                                             [("2026-11-30",1),("2026-12-07",2)]]})
        record=weekly_topics.save_digest(self.root,3,body,raw,datetime(2026,12,16,tzinfo=timezone.utc))
        review["weekly"]=[record]
        result=tracker.check_subject(self.data,run,review)["receipt"]
        self.assertEqual(result["validation"][0]["weekly"],[1,2])
        self.assertEqual(result["selection"]["selected"],"example theme")
        record["raw_counts"]=[2,1]
        with self.assertRaisesRegex(ValueError,"reproduce"):
            tracker.check_subject(self.data,run,review)
