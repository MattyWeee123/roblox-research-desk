"""Read-only localhost dashboard. All research writes go through the CLI."""

import argparse
import hashlib
import http.client
import json
from pathlib import Path
import subprocess
import sys
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import tracker


HERE = Path(__file__).resolve().parent
HOST = "127.0.0.1"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/index.html": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


def _identity(data_dir):
    # Distinguish other checkouts and data directories without sending local paths.
    return hashlib.sha256(f"{HERE}\n{data_dir.resolve()}".encode()).hexdigest()


class Handler(BaseHTTPRequestHandler):
    server_version = "ResearchDesk"
    sys_version = ""
    timeout = 5

    def log_request(self, *args):
        pass  # Don't fill the local log with dashboard refreshes.

    def _reply(self, status, body=b"", mime="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        ))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _local_host(self):
        return self.headers.get_all("Host") in (
            [f"{HOST}:{self.server.server_port}"],
            [f"localhost:{self.server.server_port}"],
        )

    def do_HEAD(self):
        if self.path != "/" or not self._local_host():
            return self._reply(403)
        self.send_response(204)
        self.send_header("X-Research-Desk", self.server.identity)
        self.end_headers()

    def do_GET(self):
        if not self._local_host():
            return self._reply(403, b"Local requests only.")
        path, _, query = self.path.partition("?")
        if path == "/favicon.ico":
            return self._reply(204)
        if path in ASSETS:
            name, mime = ASSETS[path]
            return self._file(HERE / "web" / name, mime)
        if path not in ("/api/state", "/report"):
            return self._reply(404, b"Not found.")
        if self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
            return self._reply(403, b"Same origin only.")
        params = parse_qs(query, keep_blank_values=True)
        ids = params.get("run", [])
        if set(params) - {"run"} or len(ids) > 1 or (ids and not tracker.RUN_ID.fullmatch(ids[0])):
            return self._reply(400, b"Invalid run query.")
        data_dir = self.server.data_dir
        run_id = ids[0] if ids else None
        if path == "/report":
            if not run_id:
                return self._reply(400, b"Specify a run.")
            revised = tracker.withdrawal(data_dir, run_id)
            if revised and tracker.read(data_dir, run_id).get("finished"):
                return self._file(revised, "text/plain")
            return self._file(data_dir / "runs" / run_id / "report.md", "text/plain")
        try:
            payload = json.dumps(tracker.state(data_dir, run_id), allow_nan=False).encode()
        except KeyError:
            return self._reply(404, b"Run not found.")
        except Exception:
            traceback.print_exc()
            return self._reply(500, b"Unable to read progress. Check the server log.")
        self._reply(200, payload, "application/json")

    def _file(self, path, mime):
        try:
            if path.resolve(strict=True) != path or not path.is_file():
                return self._reply(404, b"Not found.")
            content = path.read_bytes()
        except (OSError, RuntimeError):
            return self._reply(404, b"Not found.")
        self._reply(200, content, mime)


class DeskServer(ThreadingHTTPServer):
    def __init__(self, port, data_dir):
        self.data_dir = data_dir.resolve()
        self.identity = _identity(self.data_dir)
        super().__init__((HOST, port), Handler)


def serve(port: int, data_dir: Path):
    with DeskServer(port, data_dir) as server:
        server.serve_forever()


def _running(port, data_dir):
    conn = http.client.HTTPConnection(HOST, port, timeout=0.75)
    try:
        conn.request("HEAD", "/")
        response = conn.getresponse()
        if response.status == 204 and response.getheader("X-Research-Desk") == _identity(data_dir):
            return True
    except ConnectionRefusedError:
        return False
    except (OSError, http.client.HTTPException):
        pass
    finally:
        conn.close()
    raise RuntimeError(f"Port {port} is busy or belongs to another workspace. Choose another port.")


def ensure_server(port: int, data_dir: Path) -> str:
    """Return this workspace's dashboard URL, starting a detached process if needed."""
    if not 1 <= port <= 65535:
        raise ValueError("Use a port from 1 to 65535.")
    url = f"http://{HOST}:{port}/"
    if _running(port, data_dir):
        return url
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    log = data_dir / "server.log"
    with log.open("ab") as output:
        child = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--port", str(port),
             "--data-dir", str(data_dir.resolve())],
            stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if _running(port, data_dir):
            return url
        if child.poll() is not None:
            break
        time.sleep(0.05)
    raise RuntimeError(f"Dashboard could not start. Check {log}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path, default=HERE / ".desk")
    args = parser.parse_args()
    serve(args.port, args.data_dir)
