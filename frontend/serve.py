"""Run with python -m frontend.serve from the repository root."""
import argparse
from functools import lru_cache
from http.server import SimpleHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .replay import POLICIES, active_cases, profile, replay
from .live import Sessions

ROOT = Path(__file__).resolve().parent
SESSIONS = Sessions()

@lru_cache(maxsize=12)
def encoded_replay(case, seed):
    return json.dumps(replay(case, seed), separators=(",", ":"), allow_nan=False).encode()


class Handler(SimpleHTTPRequestHandler):
    def local_request(self):
        host = self.headers.get("Host", "")
        try:
            name = urlsplit("//" + host).hostname
        except ValueError:
            return False
        origin = self.headers.get("Origin")
        return name in {"127.0.0.1", "localhost"} and (not origin or origin == "http://" + host)

    def send_data(self, payload, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if not self.local_request():
            self.send_data(b'{"error":"The simulator is local only."}', 403)
            return
        url = urlsplit(self.path)
        if url.path == "/api/cases":
            self.send_data(json.dumps(active_cases()).encode())
        elif url.path == "/api/profile":
            self.send_data(json.dumps(profile()).encode())
        elif url.path == "/api/replay":
            try:
                query = parse_qs(url.query)
                case = query.get("case", ["guarded"])[0]
                seed = int(query.get("seed", ["42"])[0])
                if case not in {c["id"] for c in active_cases()} or not 0 <= seed <= 2**31 - 1:
                    raise ValueError
            except ValueError:
                self.send_data(b'{"error":"Unknown case or invalid seed."}', 400)
                return
            try:
                payload = encoded_replay(case, seed)
            except (RuntimeError, ValueError) as exc:
                self.send_data(json.dumps({"error": str(exc)}).encode(), 422)
                return
            self.send_data(payload)
        elif url.path in {"/", "/replay"}:
            current = profile()
            if url.path == "/" and not current["live"]:
                self.send_response(302)
                self.send_header("Location", "/replay?case=" + current["default_replay"])
                self.end_headers()
                return
            self.path = "/live.html" if url.path == "/" else "/index.html"
            super().do_GET()
        elif url.path in {"/index.html", "/live.html", "/live-app.js", "/live.css", "/app.js", "/scene.js", "/styles.css"} or (
                url.path.startswith("/node_modules/three/") and
                (ROOT / url.path.lstrip("/")).resolve().is_relative_to(ROOT / "node_modules" / "three") and
                url.path.endswith(".js")):
            super().do_GET()
        else:
            self.send_error(404)


    def do_POST(self):
        path = urlsplit(self.path).path
        parts = path.strip("/").split("/")
        if not self.local_request():
            self.send_data(b'{"error":"Live controls are local only."}', 403)
            return
        if parts[:2] != ["api", "live"]:
            self.send_error(404)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 2 or size > 1024 or self.headers.get_content_type() != "application/json":
                raise ValueError
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            self.send_data(b'{"error":"Expected a small JSON request."}', 400)
            return
        if parts == ["api", "live", "start"]:
            case, previous = request.get("case", "guarded"), request.get("previous")
            if not isinstance(case, str) or case not in POLICIES or (previous is not None and not isinstance(previous, str)):
                self.send_data(b'{"error":"Unknown live dispatch policy."}', 400)
                return
            try:
                key, mission = SESSIONS.start(case, previous)
            except ValueError as exc:
                self.send_data(json.dumps({"error": str(exc)}).encode(), 409)
                return
            self.send_data(json.dumps({"id": key, **mission.snapshot(initial=True)}).encode())
            return
        if len(parts) != 4 or parts[3] not in {"step", "storm", "close"}:
            self.send_error(404)
            return
        key, action = parts[2:]
        if action == "close":
            SESSIONS.remove(key)
            self.send_data(b'{}')
            return
        mission = SESSIONS.get(key)
        if mission is None:
            self.send_data(b'{"error":"Mission expired. Press Start to begin a new one."}', 404)
            return
        try:
            frame = mission.trigger_storm() if action == "storm" else mission.advance()
            self.send_data(json.dumps(frame, separators=(",", ":"), allow_nan=False).encode())
        except Exception:
            SESSIONS.remove(key)
            self.log_error("Live mission stopped after an internal error")
            self.send_data(b'{"error":"Mission stopped. Press Start to try again."}', 500)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if not (ROOT / "node_modules/three/build/three.module.js").is_file():
        parser.error("Three.js is missing. Run: npm ci --prefix frontend")

    def handler(*a, **kw):
        return Handler(*a, directory=str(ROOT), **kw)

    with HTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"Kovai Replay: http://localhost:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            SESSIONS.close()


if __name__ == "__main__":
    main()
