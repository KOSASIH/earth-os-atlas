"""ATLAS API — mint ATLAS from a proof.

POST /api/mint.py
Body: {proof_id, base_value?, confidence?}
Returns: {minted, rate, halvings, next_halving_days, supply_cap}

Implements the 4-year halving curve from src/ledger/mint.py.
Stateless demo: minting is computed, not persisted.
"""

from http.server import BaseHTTPRequestHandler
from decimal import Decimal, ROUND_HALF_UP
import json
import time

# Protocol constants — mirror src/ledger/mint.py
GENESIS_SUPPLY = Decimal("1000000000")
HALVING_INTERVAL = Decimal(str(4 * 365 * 24 * 3600))  # seconds
BASE_REWARD = Decimal("100")
# Fixed genesis epoch so the halving clock is deterministic across cold starts
GENESIS_EPOCH = 1764547200.0  # 2025-12-01T00:00:00Z


class handler(BaseHTTPRequestHandler):
    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Atlas-Key")
        self.end_headers()

    def do_POST(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b"{}"
            data = json.loads(raw.decode("utf-8") or "{}")
        except (ValueError, json.JSONDecodeError):
            return self._send(400, {"error": "invalid_json"})

        proof_id = str(data.get("proof_id", "")).strip()
        if not proof_id:
            return self._send(400, {"error": "proof_id_required"})

        try:
            confidence = float(data.get("confidence", 0.9))
        except (TypeError, ValueError):
            return self._send(400, {"error": "invalid_confidence"})
        if not 0.0 < confidence <= 1.0:
            return self._send(400, {"error": "confidence_out_of_range", "range": "(0, 1]"})

        elapsed = max(0.0, time.time() - GENESIS_EPOCH)
        halvings = int(Decimal(str(elapsed)) / HALVING_INTERVAL)
        rate = BASE_REWARD / (2 ** halvings)

        # Mint amount scales with the proof's base value and confidence
        try:
            base_value = Decimal(str(data.get("base_value", 100)))
        except Exception:
            base_value = Decimal("100")
        if base_value <= 0:
            base_value = Decimal("100")

        minted = (rate * (base_value / Decimal("100")) * Decimal(str(confidence)))
        minted = minted.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

        elapsed_in_epoch = elapsed - (halvings * float(HALVING_INTERVAL))
        seconds_to_next = float(HALVING_INTERVAL) - elapsed_in_epoch

        self._send(200, {
            "proof_id": proof_id,
            "minted": str(minted),
            "confidence": confidence,
            "base_reward": str(rate),
            "halvings_elapsed": halvings,
            "next_halving_in_days": round(seconds_to_next / 86400, 1),
            "genesis_supply_cap": str(GENESIS_SUPPLY),
            "curve": "100 ATLAS base, halving every 4 years",
            "note": "Stateless demo — production minting persists to the ATLAS ledger",
            "timestamp": time.time(),
        })

    def log_message(self, fmt, *args):
        return
