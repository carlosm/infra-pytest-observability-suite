"""Thread-safe Alertmanager webhook sink (`obs-webhook-sink`) for notification assertions."""

from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse


class SinkStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: list[dict[str, Any]] = []

    def record(self, path: str, payload: dict[str, Any]) -> None:
        with self._lock:
            entry = dict(payload)
            entry["_sink_path"] = path
            self._items.append(entry)

    def received(
        self, *, path: str | None = None, run_id: str | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            out: list[dict[str, Any]] = []
            for item in self._items:
                if path and item.get("_sink_path") != path:
                    continue
                if run_id and item.get("commonLabels", {}).get("run_id") != run_id:
                    continue
                out.append(item)
            return out

    def clear(self) -> None:
        with self._lock:
            self._items.clear()


def serve_sink(host: str = "0.0.0.0", port: int = 18080) -> ThreadingHTTPServer:
    store = SinkStore()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/healthz":
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")
                return
            if parsed.path == "/received":
                qs = parse_qs(parsed.query)
                path_f = qs.get("path", [None])[0]
                run_f = qs.get("run_id", [None])[0]
                items = store.received(path=path_f, run_id=run_f)
                body = json.dumps({"items": items}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            if self.path == "/clear":
                store.clear()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"cleared":true}')
                return
            if self.path in {"/pager", "/ticket", "/webhook"}:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length else b"{}"
                payload = json.loads(raw.decode("utf-8"))
                store.record(self.path, payload)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Alertmanager webhook capture sink")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=18080)
    args = parser.parse_args()
    srv = serve_sink(args.host, args.port)
    srv.serve_forever()
