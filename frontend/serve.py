"""Run with python -m frontend.serve from the repository root."""
import argparse
from functools import lru_cache
from http.server import SimpleHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .replay import CASES, replay

ROOT = Path(__file__).resolve().parent

@lru_cache(maxsize=12)
def encoded_replay(case, seed):
    return json.dumps(replay(case, seed), separators=(",", ":"), allow_nan=False).encode()


class Handler(SimpleHTTPRequestHandler):
    def send_data(self, payload, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/api/cases":
            self.send_data(json.dumps(CASES).encode())
        elif url.path == "/api/replay":
            try:
                query = parse_qs(url.query)
                case = query.get("case", ["guarded"])[0]
                seed = int(query.get("seed", ["42"])[0])
                if case not in {c["id"] for c in CASES} or not 0 <= seed <= 2**31 - 1:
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
        elif url.path in {"/", "/index.html", "/app.js", "/scene.js", "/styles.css"} or (
                url.path.startswith("/node_modules/three/") and
                (ROOT / url.path.lstrip("/")).resolve().is_relative_to(ROOT / "node_modules" / "three") and
                url.path.endswith(".js")):
            super().do_GET()
        else:
            self.send_error(404)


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
        server.serve_forever()


if __name__ == "__main__":
    main()
