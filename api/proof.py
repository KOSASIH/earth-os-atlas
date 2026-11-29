"""ATLAS API — create a contribution proof.

POST /api/proof.py
Body: {creator_id, category, tier, hours, description?}
Returns: {proof_id, creator_id, category, tier, hours, base_value, can_mint}

Mirrors src/atlas_core/value_recognition.py with zero external deps so it
runs cleanly on Vercel's Python runtime.
"""

from http.server import BaseHTTPRequestHandler
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import time
import uuid

# Complexity tier multipliers — mirrors COMPLEXITY_TIERS in atlas_core
TIERS = {
    "micro": Decimal("1.0"),
    "small": Decimal("5.0"),
    "medium": Decimal("25.0"),
    "large": Decimal("125.0"),
    "massive": Decimal("625.0"),
    "planetary": Decimal("3125.0"),
}

CATEGORIES = {
    "SOLVED_PROBLEM": "1.05",
    "CREATED_KNOWLEDGE": "1.15",
    "BUILT_INFRASTRUCTURE": "1.05",
    "HEALED_BIOLOGICAL": "1.25",
    "PROTECTED_SYSTEMS": "1.10",
    "OPTIMIZED_PROCESS": "1.05",
    "CONNECTED_PEOPLE": "1.00",
    "RESTORED_ECOLOGICAL": "1.10",
    "ADVANCED_ART": "1.00",
    "DISTRIBUTED_FAIRLY": "1.05",
    "PREVENTED_HARM": "1.10",
    "CREATED_BEAUTY": "1.00",
}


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

        creator_id = str(data.get("creator_id", "")).strip()
        category = str(data.get("category", "")).strip().upper()
        tier = str(data.get("tier", "")).strip().lower()
        description = str(data.get("description", ""))

        if not creator_id:
            return self._send(400, {"error": "creator_id_required"})
        if category not in CATEGORIES:
            return self._send(400, {
                "error": "invalid_category",
                "valid": sorted(CATEGORIES.keys()),
            })
        if tier not in TIERS:
            return self._send(400, {
                "error": "invalid_tier",
                "valid": sorted(TIERS.keys()),
            })

        try:
            hours = Decimal(str(data.get("hours", 0)))
        except Exception:
            return self._send(400, {"error": "invalid_hours"})
        if hours <= 0 or hours > 10000:
            return self._send(400, {"error": "hours_out_of_range", "max": 10000})

        # base_value = tier_multiplier * hours * category_multiplier
        base = TIERS[tier] * hours * Decimal(CATEGORIES[category])
        base_value = base.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

        proof_id = str(uuid.uuid4())
        content_hash = hashlib.sha256(
            f"{creator_id}:{category}:{tier}:{hours}:{description}".encode()
        ).hexdigest()

        self._send(201, {
            "proof_id": proof_id,
            "creator_id": creator_id,
            "category": category,
            "tier": tier,
            "hours": str(hours.quantize(Decimal("0.01"))),
            "description": description,
            "base_value": str(base_value),
            "category_multiplier": CATEGORIES[category],
            "tier_multiplier": str(TIERS[tier]),
            "can_mint": False,  # requires >= 2 attestations
            "attestations_required": 2,
            "artifact_hash": content_hash,
            "timestamp": time.time(),
        })

    def log_message(self, fmt, *args):
        return
