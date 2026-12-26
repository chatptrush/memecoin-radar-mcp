from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from daytrader.engine import run_backtest, scan_watchlist
from daytrader.models import SessionConfig

STATIC_DIR = Path(__file__).resolve().parent / "static"


class DashboardHandler(BaseHTTPRequestHandler):
    sample_default = False

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: dict, code: int = 200) -> None:
        self._send(code, json.dumps(payload, allow_nan=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path in {"/", "/index.html"}:
            html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
            html = html.replace("__SAMPLE_DEFAULT__", "sample" if self.sample_default else "live")
            self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/health":
            self._json({"ok": True, "paper": True})
            return
        if parsed.path in {"/api/scan", "/api/backtest"}:
            query = parse_qs(parsed.query)
            sample = query.get("sample", ["1" if self.sample_default else "0"])[0] == "1"
            interval = query.get("interval", ["1d"])[0]
            range_ = query.get("range", ["6mo" if interval == "1d" else "5d"])[0]
            cash = float(query.get("cash", ["10000"])[0])
            config = SessionConfig(starting_cash=cash)
            try:
                if parsed.path == "/api/scan":
                    result = scan_watchlist(config=config, interval=interval, range_=range_, sample=sample)
                else:
                    result = run_backtest(config=config, interval=interval, range_=range_, sample=sample)
                self._json(result.to_dict())
            except Exception as exc:  # pragma: no cover - surfaced to the UI
                self._json({"error": str(exc)}, code=500)
            return
        self._json({"error": "not found"}, code=404)


def serve_dashboard(host: str = "127.0.0.1", port: int = 8765, sample: bool = False) -> None:
    DashboardHandler.sample_default = sample
    server = ThreadingHTTPServer((host, port), DashboardHandler)
    print(f"Paper day-trading dashboard: http://{host}:{port}")
    print("Paper trading only. Net profit includes wins, losses, fees, and slippage.")
    server.serve_forever()
