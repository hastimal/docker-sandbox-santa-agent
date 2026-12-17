"""Santa game server: static web UI + JSON mission API (Python standard library only).

Runs INSIDE the Docker Sandbox (started by scripts/run_game.sh); the sandbox
port is published to the host so the browser can reach it. Every gift is
processed here by MissionSession, i.e. by the real, instrumented workflow.

  python -m santa_agent.game_server [--host 0.0.0.0] [--port 8080]

API
  GET  /api/health
  GET  /api/scenarios
  GET  /api/mission/status
  POST /api/mission/start   {"scenario": "christmas-chaos"}
  POST /api/mission/next
  POST /api/mission/reset
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import re
import signal
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .paths import REPO_ROOT
from .session import MissionSession, SessionError, available_scenarios

WEB_ROOT = REPO_ROOT / "web"
MAX_BODY = 4096
SCENARIO_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


class GameState:
    """One mission at a time, shared by all requests."""

    def __init__(self, session_factory=MissionSession):
        self.lock = threading.Lock()
        self.session: MissionSession | None = None
        self.factory = session_factory

    def status(self) -> dict:
        with self.lock:
            return self.session.state() if self.session else {"active": False}

    def start(self, scenario: str) -> dict:
        with self.lock:
            if self.session:
                self.session.abort()
            self.session = None
            self.session = self.factory(scenario)
            return self.session.state()

    def next(self) -> dict:
        with self.lock:
            if not self.session:
                raise SessionError("no mission running; POST /api/mission/start first")
            return self.session.next()

    def reset(self) -> dict:
        with self.lock:
            if self.session:
                self.session.abort()
            self.session = None
            return {"active": False}


def make_handler(state: GameState, web_root: Path = WEB_ROOT):
    class Handler(BaseHTTPRequestHandler):
        server_version = "SantaGame/1.1"

        # -- helpers ----------------------------------------------------------
        def _json(self, code: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _error(self, code: int, message: str) -> None:
            self._json(code, {"error": message})

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ValueError("request body too large")
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            try:
                body = json.loads(raw)
            except json.JSONDecodeError:
                raise ValueError("body must be JSON") from None
            if not isinstance(body, dict):
                raise ValueError("body must be a JSON object")
            return body

        def log_message(self, fmt, *args):  # quieter logs: API calls only
            if self.path.startswith("/api/"):
                super().log_message(fmt, *args)

        # -- routes -----------------------------------------------------------
        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/api/health":
                return self._json(200, {"ok": True})
            if path == "/api/scenarios":
                return self._json(200, {"scenarios": available_scenarios(), "default": "christmas-chaos"})
            if path == "/api/mission/status":
                return self._json(200, state.status())
            if path.startswith("/api/"):
                return self._error(404, "not found")
            return self._static(path)

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            try:
                body = self._body()
                if path == "/api/mission/start":
                    scenario = body.get("scenario", "christmas-chaos")
                    if not isinstance(scenario, str) or not SCENARIO_RE.match(scenario):
                        raise ValueError("scenario must be a scenario name such as 'christmas-chaos'")
                    if scenario not in available_scenarios():
                        raise ValueError(f"unknown scenario '{scenario}'")
                    return self._json(200, state.start(scenario))
                if path == "/api/mission/next":
                    return self._json(200, state.next())
                if path == "/api/mission/reset":
                    return self._json(200, state.reset())
            except ValueError as exc:
                return self._error(400, str(exc))
            except SessionError as exc:
                return self._error(409, str(exc))
            return self._error(404, "not found")

        def do_PUT(self):
            self._error(405, "method not allowed")

        do_DELETE = do_PATCH = do_PUT

        def _static(self, path: str):
            rel = "index.html" if path in ("", "/") else path.lstrip("/")
            target = (web_root / rel).resolve()
            if web_root.resolve() not in target.parents or not target.is_file():
                return self._error(404, "not found")
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(target.name)[0] or "application/octet-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return Handler


def serve(host: str = "0.0.0.0", port: int = 8080) -> None:
    state = GameState()
    server = ThreadingHTTPServer((host, port), make_handler(state))

    def stop(signum, frame):  # SIGTERM from stop_game.sh: close the mission cleanly
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    print(f"🎮 Santa game server on http://{host}:{port} (inside Docker Sandbox)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        state.reset()  # aborts an unfinished mission and flushes its telemetry
        server.server_close()
        print("game server stopped", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="Santa game server")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()
    serve(args.host, args.port)


if __name__ == "__main__":
    main()
