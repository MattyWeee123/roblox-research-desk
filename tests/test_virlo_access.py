"""Credential checks use synthetic inputs and mocked system calls only."""
from contextlib import redirect_stdout
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import virlo_access as access
import social
import topic_trends


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch("sys.platform", "darwin").start()
        self.net = patch("http.client.HTTPSConnection").start()
        self.local = patch("virlo_access.from_keychain", return_value="").start()
        self.clip = patch("subprocess.check_output").start()
        self.system = patch("subprocess.run").start()
        self.token = "virlo_tkn_" + "x"*30
        self.clip.return_value = self.token.encode()
        patch.dict("os.environ", {}, clear=True).start()

    def test_import(self):
        reply = self.net.return_value.getresponse.return_value
        reply.status = 200
        reply.read.return_value = b'{"data":{"credits_remaining":75}}'
        self.local.side_effect = ["", self.token]
        self.system.return_value.returncode = 0
        self.assertEqual(access.run("import-clipboard"),
                         dict(verified=True, credits_remaining=75, saved=True))
        self.net.return_value.request.assert_called_once_with("GET", "/v1/account/balance",
                headers={"Authorization": "Bearer "+self.token})
        save, clear = self.system.call_args_list
        self.assertEqual(save.args[0], [access.SECURITY, "-i"])
        self.assertNotIn(b" -U ", save.kwargs["input"])
        self.assertEqual(clear.args[0], ["/usr/bin/pbcopy"])

    def test_refuse_wrong_clipboard_or_existing_key(self):
        self.clip.return_value = b"some unrelated text"
        self.assertFalse(access.run("import-clipboard")["verified"])
        self.local.return_value = self.token
        self.assertFalse(access.run("import-clipboard")["verified"])
        self.clip.assert_called_once()
        self.net.assert_not_called()
        self.system.assert_not_called()

    def test_reject_redirect(self):
        reply = self.net.return_value.getresponse.return_value
        reply.status = 302
        self.assertEqual(access.run("import-clipboard"), dict(verified=False, http_status=302))
        reply.read.assert_not_called()
        self.system.assert_not_called()

    def test_no_secret_in_error(self):
        self.local.return_value = self.token
        self.net.side_effect = OSError(self.token)
        with redirect_stdout(StringIO()) as buf:
            self.assertEqual(access.main(["check"]), 1)
        self.assertNotIn(self.token, buf.getvalue())
        self.assertIs(json.loads(buf.getvalue())["verified"], False)

    def test_plans_never_read_key(self):
        with redirect_stdout(StringIO()):
            social.main([])
            social.main(["--formats-only"])
            topic_trends.main([])
            topic_trends.main(["--today"])
            topic_trends.main(["--check-format", "cue"])
        self.local.assert_not_called()
        self.net.assert_not_called()
        self.local.return_value = self.token
        self.assertEqual(access.credential(), self.token)
        with patch.dict("os.environ", {"VIRLO_API_KEY":"override"}):
            self.assertEqual(access.credential(), "override")


class ManualRunTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        patch.object(access, "LEDGER", self.folder).start()
        self.run_id = "20261215-203817-d6e8"
        self.ledger = self.folder / "manual" / (self.run_id + ".json")
        self.key = "synthetic-key-only"
        patch.object(access, "credential", return_value=self.key).start()
        self.balance = patch.object(access, "balance", return_value=dict(
            verified=True, credits_remaining=935, auto_top_up=False)).start()
        self.network = patch("http.client.HTTPSConnection", side_effect=AssertionError).start()

    def cli(self, tool, *args, status=0, standalone=False):
        if not standalone:
            args = ("--run-id", self.run_id, *args)
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(tool.main(["--live", *args]), status)
        self.assertNotIn(self.key, out.getvalue())
        return json.loads(out.getvalue())

    def test_legacy_batches_cannot_spend_against_a_short_form_study(self):
        with patch.object(access.tracker, "read", return_value={"workflow":access.tracker.WORKFLOW}):
            for tool in (social, topic_trends):
                result = self.cli(tool, status=2)
                self.assertIn("culture.py", result["error"])
        self.balance.assert_not_called()
        self.assertFalse(self.ledger.exists())

    def test_format_first_run(self):
        replies = [{"data":[]}] + [{"data":{"videos":[]}} for _ in range(4)]
        with patch.object(social, "request", side_effect=replies) as search, \
             patch.object(topic_trends, "fetch", return_value={"data":[]}) as fetch:
            self.cli(social, "--formats-only")
            search.assert_called_once_with(self.key)
            self.cli(social, "--formats-only", status=2)
            self.cli(social, "--formats", status=2)
            self.cli(topic_trends, "--today")
            fetch.assert_called_once()
            self.assertIn("/v1/topic-trends/today?", fetch.call_args.args[1])
            self.cli(topic_trends, "--check-format", "one cue|alternative")
            self.assertEqual(search.call_count, 4)
            for call in search.call_args_list[1:]:
                self.assertEqual(call.args[1]["topics"], ["Roblox", "one cue|alternative"])
            self.cli(topic_trends, "--check", "another", status=2)
            self.cli(social, "--platform", "tiktok")
            self.assertEqual(search.call_count, 5)
        self.assertEqual(json.loads(self.ledger.read_text()),
                         {"formats":25, "topics":25, "subject":15, "social":5})

    def test_old_reservations_are_untouched(self):
        old = self.folder / "2026-12-14.json"
        old.write_text('{"topics":50,"subject":15}')
        with patch.object(topic_trends, "fetch", return_value={"data":[]}) as fetch:
            self.cli(topic_trends, "--today")
            fetch.assert_called_once()
        self.assertEqual(old.read_text(), '{"topics":50,"subject":15}')
        self.assertEqual(json.loads(self.ledger.read_text()), {"topics":25})

    def test_standalone_commands_use_separate_runs(self):
        with patch.object(social, "request", return_value={"data":[]}) as search:
            for _ in range(2):
                self.cli(social, "--formats-only", standalone=True)
        self.assertEqual(search.call_count, 2)
        files = list(self.ledger.parent.glob("*.json"))
        self.assertEqual(len(files), 2)
        for path in files:
            self.assertEqual(json.loads(path.read_text()), {"formats":25})

    def test_required_subject_and_format_preference_share_one_run(self):
        replies = [{"data": []}] + [{"data": {"videos": []}} for _ in range(3)]
        with patch.object(social, "request", side_effect=replies) as search, \
             patch.object(topic_trends, "fetch", return_value={"data":[]}) as fetch:
            self.cli(social, "--formats-only")
            self.cli(topic_trends, "--today")
            self.cli(topic_trends, "--check", "subject|alias", "--prefer-format", "visual cue")
            self.cli(topic_trends, "--check-format", "visual cue", status=2)
            self.cli(topic_trends, "--check", "second idea", status=2)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(search.call_count, 4)
        for call in search.call_args_list[1:]:
            self.assertEqual(call.args[1]["topics"], ["Roblox", "subject|alias"])
            self.assertEqual(call.args[1]["looks_like"], "visual cue")
        self.assertEqual(json.loads(self.ledger.read_text()),
                         {"formats":25, "topics":25, "subject":15})

    def test_all_batches_allowed_with_prepaid_balance(self):
        self.assertIsNone(access.reserve(self.key, "culture", 45, run_id=self.run_id))
        self.assertIsNone(access.reserve(self.key, "check1", 1, run_id=self.run_id))
        self.assertIsNone(access.reserve(self.key, "check123", 1, run_id=self.run_id))
        self.assertIsNone(access.reserve(self.key, "topics", 50, run_id=self.run_id))
        self.assertIsNone(access.reserve(self.key, "social", 600, run_id=self.run_id))
        self.assertIsNotNone(access.reserve(self.key, "check1", 1, run_id=self.run_id))
        self.assertEqual(json.loads(self.ledger.read_text()),
                         {"culture":45, "check1":1, "check123":1, "topics":50, "social":600})
        self.assertIsNone(access.reserve(self.key, "culture", 45, run_id="new-run"))
        self.assertIsNotNone(access.reserve(self.key, "culture", 45, run_id=self.run_id))

    def test_concurrent_workers(self):
        def reserve(_):
            return access.reserve(self.key, "culture", 45, run_id=self.run_id)
        with ThreadPoolExecutor(max_workers=8) as workers:
            results = list(workers.map(reserve, range(16)))
        self.assertEqual(results.count(None), 1)
        self.assertEqual(json.loads(self.ledger.read_text()), {"culture":45})

    def test_id_stage_and_cost_validation(self):
        for invalid in ("", "invalid/path", "..", "../run", "a"*97, self.key,
                        "virlo_tkn_test", 10):
            self.assertIsNotNone(access.reserve(self.key, "culture", 45, run_id=invalid))
        for bad_stage in ("check0", "check-1", "check01", "other", []):
            self.assertIsNotNone(access.reserve(self.key, bad_stage, 1, run_id=self.run_id))
        for cost in (-1, 0, True, 1.5):
            self.assertIsNotNone(access.reserve(self.key, "culture", cost, run_id=self.run_id))
        self.balance.assert_not_called()
        self.assertFalse(self.ledger.parent.exists())

    def test_refills_insufficient_credit_or_corrupt_ledger(self):
        base = dict(verified=True, credits_remaining=65, auto_top_up=False)
        for config in (dict(base, auto_top_up=True), dict(base, credits_remaining=49),
                       dict(base, credits_remaining=True), dict(base, verified=False),
                       {"verified":True, "credits_remaining":65}, {"verified":False}):
            self.balance.return_value = config
            self.cli(topic_trends, status=2)
        self.assertEqual(list(self.folder.iterdir()), [])
        self.balance.return_value = base
        self.cli(social, "--pages", "40", status=2)
        self.ledger.parent.mkdir()
        self.ledger.write_text('{"topics":-50}')
        self.cli(topic_trends, "--check", "example", status=2)
        self.assertEqual(self.ledger.read_text(), '{"topics":-50}')
        self.network.assert_not_called()

    def test_error_cannot_retry_stage(self):
        with patch.object(topic_trends, "fetch", side_effect=OSError) as fetch:
            self.cli(topic_trends, status=1)
            self.cli(topic_trends, status=2)
            fetch.assert_called_once()
        self.assertEqual(json.loads(self.ledger.read_text()), {"topics":50})
