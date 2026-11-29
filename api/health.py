"""ATLAS API — health check endpoint.

Vercel Python serverless function. Stdlib only for fast cold starts.
GET /api/health.py  ->  {status, version, network, timestamp}
"""

from http.server import BaseHTTPRequestHandler
import json
import time

VERSION = "3.7.0"
NETWORK = "mainnet"


class handler(BaseHTTPRequestHandler):
    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self._send(200, {
            "status": "ok",
            "service": "atlas-earth-os",
            "version": VERSION,
            "network": NETWORK,
            "layers": 31,
            "phases": 19,
            "timestamp": time.time(),
        })

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Atlas-Key")
        self.end_headers()

    def log_message(self, fmt, *args):
        return  # silence default stderr logging
