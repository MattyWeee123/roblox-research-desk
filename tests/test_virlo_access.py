"""Credential checks use synthetic inputs and mocked system calls only."""
from contextlib import redirect_stdout
from io import StringIO
import json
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
            topic_trends.main([])
        self.local.assert_not_called()
        self.net.assert_not_called()
        self.local.return_value = self.token
        self.assertEqual(access.credential(), self.token)
        with patch.dict("os.environ", {"VIRLO_API_KEY":"override"}):
            self.assertEqual(access.credential(), "override")
