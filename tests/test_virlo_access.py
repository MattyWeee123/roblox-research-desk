"""Credential checks use synthetic inputs and mocked system calls only."""
from contextlib import redirect_stdout
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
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


class WeeklyBudgetTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        patch.object(access, "LEDGER", self.folder).start()
        self.clock = patch.object(access, "datetime").start()
        self.clock.now.return_value = datetime(2026, 12, 15, 7, tzinfo=access.LOCAL)
        self.key = "synthetic-key-only"
        patch.object(access, "credential", return_value=self.key).start()
        self.balance = patch.object(access, "balance", return_value=dict(
            verified=True, credits_remaining=65, auto_top_up=False)).start()
        self.network = patch("http.client.HTTPSConnection", side_effect=AssertionError).start()

    def cli(self, tool, *args, status=0):
        with redirect_stdout(StringIO()) as out:
            self.assertEqual(tool.main(["--live", *args]), status)
        self.assertNotIn(self.key, out.getvalue())
        return json.loads(out.getvalue())

    def test_format_first_week(self):
        replies = [{"data":[]}] + [{"data":{"videos":[]}} for _ in range(3)]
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
            self.cli(social, "--platform", "tiktok", status=2)
        self.assertEqual(json.loads((self.folder / "2026-12-14.json").read_text()),
                         {"formats":25, "topics":25, "subject":15})

    def test_legacy_spend_still_counts(self):
        (self.folder / "2026-12-14.json").write_text('{"topics":50,"subject":15}')
        self.cli(social, "--formats-only", status=2)
        self.cli(topic_trends, "--check-format", "demo", status=2)
        self.network.assert_not_called()

    def test_required_subject_and_format_preference_stay_in_one_week(self):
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
        self.assertEqual(json.loads((self.folder / "2026-12-14.json").read_text()),
                         {"formats":25, "topics":25, "subject":15})

    def test_whole_week_and_repeated_stages(self):
        with patch.object(topic_trends, "fetch", return_value={"data":[]}) as fetch, \
             patch.object(social, "request", return_value={"data":{"videos":[]}}) as search:
            self.cli(topic_trends)
            self.cli(topic_trends, "--today", status=2)
            self.cli(social, "--formats", status=2)
            self.cli(topic_trends, "--check", "example")
            self.cli(topic_trends, "--check", "different", status=2)
            self.cli(social, "--platform", "tiktok", status=2)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(search.call_count, 3)
        self.assertEqual(json.loads((self.folder / "2026-12-14.json").read_text()),
                         {"topics":50, "subject":15})

    def test_concurrent_workers(self):
        with ThreadPoolExecutor(max_workers=8) as workers:
            results = list(workers.map(lambda _: access.reserve(self.key, "subject", 15), range(16)))
        self.assertEqual(results.count(None), 1)

    def test_week_rollover_uses_eastern_local_time(self):
        sunday = datetime(2026, 12, 21, 4, 59, tzinfo=timezone.utc)
        self.clock.now.side_effect = lambda zone: sunday.astimezone(zone)
        self.assertIsNone(access.reserve(self.key, "topics", 50))
        self.assertIsNotNone(access.reserve(self.key, "topics", 50))
        sunday = sunday.replace(hour=5)
        self.assertIsNone(access.reserve(self.key, "topics", 50))

    def test_refills_insufficient_credit_or_corrupt_ledger(self):
        for config in ({"auto_top_up":True, "credits_remaining":65},
                       {"auto_top_up":False, "credits_remaining":49}, {"credits_remaining":65},
                       {"verified":False}):
            self.balance.return_value = config
            self.cli(topic_trends, status=2)
        self.assertEqual(list(self.folder.iterdir()), [])
        self.balance.return_value = dict(verified=True, auto_top_up=False, credits_remaining=1000)
        self.cli(social, "--pages", "40", status=2)
        (self.folder / "2026-12-14.json").write_text('{"topics":-50}')
        self.cli(topic_trends, "--check", "example", status=2)
        self.network.assert_not_called()

    def test_error_cannot_reopen_budget(self):
        with patch.object(topic_trends, "fetch", side_effect=OSError) as fetch:
            self.cli(topic_trends, status=1)
            self.cli(topic_trends, status=2)
            fetch.assert_called_once()
        self.cli(social, "--formats", status=2)
