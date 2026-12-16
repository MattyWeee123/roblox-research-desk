"""Synthetic dashboard checks on a temporary loopback port."""

import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import dashboard
import tracker


RUN = "20261215-142023-7ae8"


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.server = dashboard.DeskServer(0, self.root)
        self.port = self.server.server_port
        thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, path, method="GET", **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
        try:
            connection.request(method, path, headers=headers)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def test_assets_and_response_headers(self):
        for path, mime in (("/", "text/html"), ("/style.css", "text/css"), ("/app.js", "text/javascript")):
            status, headers, body = self.request(path)
            self.assertEqual(status, 200)
            self.assertTrue(body)
            self.assertEqual(headers.get_content_type(), mime)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertIsNone(headers.get("Access-Control-Allow-Origin"))
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])

    def test_latest_and_historical_state(self):
        code, headers, body = self.request("/api/state")
        self.assertEqual(code, 200)
        self.assertEqual(headers.get_content_type(), "application/json")
        self.assertEqual(json.loads(body), {"runs": [], "run": None})
        self.assertEqual(self.request(f"/api/state?run={RUN}")[0], 404)
        rid = tracker.create(self.root)
        progress = json.loads(self.request("/api/state")[2])["run"]
        self.assertEqual(progress["id"], rid)
        task = progress["stages"][0]["tasks"][0]["id"]
        tracker.mark(self.root, rid, task, "running", machine=True)
        updated = json.loads(self.request(f"/api/state?run={rid}")[2])["run"]
        self.assertEqual(updated["status"], "running")
        self.assertEqual(updated["events"][-1]["task"], task)

    def test_report_text_only_and_no_symlinks(self):
        report = self.root / "runs" / RUN / "report.md"
        report.parent.mkdir(parents=True)
        report.write_bytes(b"<script>example</script>")
        path = f"/report?run={RUN}"
        status, headers, body = self.request(path)
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "text/plain")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(body, report.read_bytes())
        report.unlink()
        self.assertEqual(self.request(path)[0], 404)
        other = self.root / "private.txt"
        other.write_text("example")
        report.symlink_to(other)
        self.assertEqual(self.request(path)[0], 404)

    def test_withdrawal_preserves_original_and_other_runs(self):
        rid = tracker.create(self.root)
        run = tracker.read(self.root, rid)
        run.update(finished="2026-12-16T00:30:00Z", report=True)
        tracker.save(self.root, run)
        folder = tracker.run_folder(self.root, rid)
        original = folder / "report.md"
        original.write_text("Original")
        overlay = self.root / "withdrawals" / (rid + ".md")
        overlay.parent.mkdir()
        overlay.write_text("Corrected")
        data = json.loads(self.request("/api/state?run=" + rid)[2])["run"]
        self.assertTrue(data["withdrawn"])
        self.assertEqual(data["decision"], "hold")
        self.assertEqual(self.request("/report?run=" + rid)[2], b"Corrected")
        self.assertEqual(tracker.read(self.root, rid), run)
        self.assertEqual(original.read_text(), "Original")
        overlay.unlink()
        overlay.symlink_to(original)
        self.assertIsNone(tracker.withdrawal(self.root, rid))
        self.assertEqual(self.request("/report?run=" + rid)[2], b"Original")
        self.assertNotIn("withdrawn", tracker.state(self.root,rid)["run"])
        other = tracker.create(self.root)
        self.assertNotIn("withdrawn", tracker.state(self.root,other)["run"])

    def test_rejects_remote_hosts_writes_and_invalid_paths(self):
        self.assertEqual(self.request("/", Host=f"example.com:{self.port}")[0], 403)
        self.assertEqual(self.request("/api/state", **{"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.request("/api/state", "POST")[0], 501)
        for path in ("/report", "/report?run=..", "/api/state?run=one&run=two",
                     "/report?run=%2e%2e%2fprivate", "/api/state?run="):
            self.assertEqual(self.request(path)[0], 400)
        for path in ("/.desk/server.log", "/../dashboard.py", "/.git/config"):
            self.assertEqual(self.request(path)[0], 404)

    def test_reuse_only_for_matching_workspace(self):
        with patch("dashboard.subprocess.Popen") as launch:
            url = dashboard.ensure_server(self.port, self.root)
            self.assertEqual(url, f"http://127.0.0.1:{self.port}/")
            with self.assertRaisesRegex(RuntimeError, "another workspace"):
                dashboard.ensure_server(self.port, self.root / "another")
            launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
