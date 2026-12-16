"""Synthetic input only. No saved conclusions or video text."""
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import evidence
import tracker
from plan import plan


def fixture():
    games = [dict(rank=n, genre="A" if n < 26 else "B") for n in range(1, 51)]
    run = dict(stages=plan(games), queue={"queue": games})
    for key, t in tracker.tasks(run).items():
        if tracker.VIDEO.fullmatch(key):
            t.update(source=f"https://youtu.be/{key.replace('.', 'x'):x<11}?t=10s", status="done")
    reading = dict(reviewer="A", support={"1": ["1@1:30", "2@1:20"], "50": ["2@2:00", "3@1:31"]},
                   contrary={"2": ["1@0:09", "3@2:22"]}, unknown=list(range(3, 50)))
    other = deepcopy(reading)
    other["reviewer"] = "B"
    rule = dict(principle="Example", criteria="Observed", exclusions="Exclude this", alternative="Another cause",
                test="Try this", readings=[reading, other])
    return run, rule


class EvidenceTests(TestCase):
    def setUp(self):
        self.run, self.rule = fixture()
        self.b = self.rule["readings"][1]

    def result(self):
        return evidence.analyze(self.run, [self.rule])[0]

    def test_one_principle_one_vote_per_game(self):
        result = self.result()
        self.assertEqual(result["counts"], dict(support=2, contrary=1, unknown=47, disputed=0))
        self.assertEqual(result["support_by_genre"], dict(A=1, B=1))
        self.assertEqual(result["excluding_largest_supporting_genre"]["A"], dict(support=1, denominator=25))
        self.assertEqual(result["positive_agreement"], 1)
        self.assertIn("&t=90s", " ".join(result["sources"][1]))

    def test_disagreement_is_visible(self):
        self.b["support"].pop("50")
        self.b["unknown"].append(50)
        result = self.result()
        self.assertEqual(result["disputed"], [50])
        self.assertEqual(result["disagreement_details"][50]["A"]["label"], "support")
        self.assertEqual(result["disagreement_details"][50]["B"]["label"], "unknown")
        self.assertEqual(result["positive_agreement"], .6667)
        self.assertEqual(result["scope"], "one genre")
        self.assertEqual(result["denominator"], 50)

    def test_available_captions_require_exact_video_and_time(self):
        with TemporaryDirectory() as d, patch("evidence.gettempdir", return_value=d):
            root = Path(d) / "browser-use" / "exports"
            root.mkdir(parents=True)
            vid = tracker.video_id(tracker.tasks(self.run)["g1.v1"]["source"])
            path = root / f"youtube-{vid}-fixture.txt"
            self.assertEqual(len(self.result()["reviewer_supplied_times"]), 6)
            path.write_text(f"Video ID: {vid}\n[1:30] Example")
            self.assertEqual(len(self.result()["reviewer_supplied_times"]), 5)
            path.write_text(f"Video ID: {vid}\n[1:31] Example")
            with self.assertRaisesRegex(ValueError, "Caption start"):
                self.result()

    def test_duplicate_empty_and_missing(self):
        with self.assertRaises(ValueError):
            evidence.read(io.StringIO('{"2": [], "2": []}'))
        for edit in (dict(reviewer="A"), dict(unknown=[]), dict(contrary={}),
                     dict(unknown=[1, *range(3, 50)]), dict(unknown=[0, *range(3, 50)])):
            bad = deepcopy(self.rule)
            bad["readings"][1].update(edit)
            with self.assertRaises(ValueError):
                evidence.analyze(self.run, [bad])

    def test_unsupported_evidence(self):
        for refs in (["1@0:41"], ["1@0:41", "1@0:42"], ["1@3:72", "3@0:09"]):
            self.b["support"]["1"] = refs
            with self.assertRaises(ValueError):
                self.result()
        self.b["support"]["1"] = ["1@0:12", "2@3:20"]
        tracker.tasks(self.run)["g1.v1"]["status"] = "skipped"
        with self.assertRaises(ValueError):
            self.result()

    def test_order_and_coverage(self):
        ids = list(tracker.tasks(self.run))
        discovery = ["trend.scan", "trend.search", "trend.activity", "trend.topics", "trend.formats"]
        self.assertEqual(len(ids), 272)
        self.assertEqual([key for key in ids if key.startswith("trend.")],
                         [*discovery, "trend.tiktok", "trend.instagram", "trend.youtube"])
        self.assertEqual(sum(bool(tracker.VIDEO.fullmatch(key)) for key in ids), 150)
        self.assertEqual(ids[-3:], ["proposal", "evaluation", "report"])
        self.assertNotIn("subject", tracker.prerequisites(self.run, "format"))
        self.assertIn("format", tracker.prerequisites(self.run, "subject"))
        self.assertIn("format", tracker.prerequisites(self.run, "apply"))
        for i, key in enumerate(discovery):
            self.assertEqual(tracker.prerequisites(self.run, key), discovery[:i])
        for platform in ("tiktok", "instagram", "youtube"):
            key = "trend." + platform
            self.assertEqual(tracker.prerequisites(self.run, key), discovery)
            self.assertIn(key, tracker.prerequisites(self.run, "format"))
            self.assertIn(key, tracker.prerequisites(self.run, "subject"))
            self.assertNotIn(key, tracker.prerequisites(self.run, "audit"))
        self.assertIn("framework", tracker.prerequisites(self.run, "apply"))
        self.assertIn("format", tracker.prerequisites(self.run, "fit"))
        self.assertIn("fit", tracker.prerequisites(self.run, "proposal"))
        self.assertIn("proposal", tracker.prerequisites(self.run, "evaluation"))
        self.assertNotIn("rank", ids)
