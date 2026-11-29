"""Bridge Aggregator — Unified routing across all bridges."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from decimal import Decimal
from enum import Enum
import time, hashlib

class RouteStatus(Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    OFFLINE = "offline"

@dataclass
class BridgeHealth:
    """Health metrics for a bridge."""
    bridge_name: str
    status: RouteStatus = RouteStatus.HEALTHY
    success_rate: float = 0.99
    avg_latency_seconds: float = 120
    liquidity_usd: Decimal = Decimal("1000000")
    security_score: float = 0.9  # 0-1
    last_check: float = field(default_factory=time.time)
    consecutive_failures: int = 0

@dataclass
class BridgeRoute:
    """A route for moving assets cross-chain."""
    route_id: str
    bridge_name: str
    source_chain: str
    dest_chain: str
    asset: str
    fee_bps: int  # basis points
    estimated_seconds: int
    min_amount: Decimal
    max_amount: Decimal
    health: BridgeHealth

    @property
    def total_score(self) -> float:
        """Composite score combining fee, speed, security."""
        fee_score = max(0, 1 - self.fee_bps / 100)
        speed_score = max(0, 1 - self.estimated_seconds / 3600)
        return (fee_score * 0.3 + speed_score * 0.3 +
                self.health.security_score * 0.4)

@dataclass
class AggregatedQuote:
    """Best quote across all routes."""
    quote_id: str
    source_chain: str
    dest_chain: str
    asset: str
    amount: Decimal
    best_route: BridgeRoute
    fee_amount: Decimal
    estimated_seconds: int
    alternatives: List[BridgeRoute] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

class BridgeAggregator:
    """
    Aggregates all bridges into a single routing layer.
    
    Finds optimal route by:
    - Lowest fee
    - Fastest settlement
    - Highest security score
    - Available liquidity
    """

    def __init__(self):
        self.bridges: Dict[str, BridgeHealth] = {}
        self.routes: List[BridgeRoute] = []
        self.quotes: Dict[str, AggregatedQuote] = {}
        self.executed: List[dict] = []

    def register_bridge(self, bridge_name: str, security_score: float = 0.9,
                       liquidity_usd: Decimal = Decimal("1000000")) -> BridgeHealth:
        """Register a bridge in the aggregator."""
        health = BridgeHealth(
            bridge_name=bridge_name,
            security_score=security_score,
            liquidity_usd=liquidity_usd,
        )
        self.bridges[bridge_name] = health
        return health

    def register_route(self, bridge_name: str, source_chain: str,
                      dest_chain: str, asset: str, fee_bps: int,
                      estimated_seconds: int,
                      min_amount: Decimal = Decimal("1"),
                      max_amount: Decimal = Decimal("1000000")) -> Optional[BridgeRoute]:
        """Register a route on an existing bridge."""
        health = self.bridges.get(bridge_name)
        if not health:
            return None
        route = BridgeRoute(
            route_id=hashlib.sha256(f"{bridge_name}:{source_chain}:{dest_chain}:{asset}".encode()).hexdigest()[:16],
            bridge_name=bridge_name,
            source_chain=source_chain, dest_chain=dest_chain,
            asset=asset, fee_bps=fee_bps,
            estimated_seconds=estimated_seconds,
            min_amount=min_amount, max_amount=max_amount,
            health=health,
        )
        self.routes.append(route)
        return route

    def quote(self, source_chain: str, dest_chain: str,
              asset: str, amount: Decimal) -> Optional[AggregatedQuote]:
        """Find the best route for a cross-chain transfer."""
        candidates = [
            r for r in self.routes
            if r.source_chain == source_chain
            and r.dest_chain == dest_chain
            and r.asset == asset
            and r.health.status == RouteStatus.HEALTHY
            and r.min_amount <= amount <= r.max_amount
        ]
        if not candidates:
            return None

        candidates.sort(key=lambda r: r.total_score, reverse=True)
        best = candidates[0]

        quote = AggregatedQuote(
            quote_id=hashlib.sha256(f"quote:{time.time()}".encode()).hexdigest()[:16],
            source_chain=source_chain, dest_chain=dest_chain,
            asset=asset, amount=amount,
            best_route=best,
            fee_amount=(amount * Decimal(best.fee_bps) / Decimal(10000)).quantize(Decimal("0.0001")),
            estimated_seconds=best.estimated_seconds,
            alternatives=candidates[1:4],
        )
        self.quotes[quote.quote_id] = quote
        return quote

    def execute(self, quote_id: str, sender: str, recipient: str) -> Optional[dict]:
        """Execute a quoted cross-chain transfer."""
        quote = self.quotes.get(quote_id)
        if not quote:
            return None
        record = {
            "execution_id": hashlib.sha256(f"exec:{quote_id}:{time.time()}".encode()).hexdigest()[:16],
            "quote_id": quote_id,
            "bridge": quote.best_route.bridge_name,
            "source_chain": quote.source_chain,
            "dest_chain": quote.dest_chain,
            "asset": quote.asset,
            "amount": str(quote.amount),
            "fee": str(quote.fee_amount),
            "sender": sender, "recipient": recipient,
            "status": "pending",
            "timestamp": time.time(),
        }
        self.executed.append(record)
        return record

    def report_failure(self, bridge_name: str) -> None:
        """Report a bridge failure, degrading its status."""
        health = self.bridges.get(bridge_name)
        if not health:
            return
        health.consecutive_failures += 1
        health.success_rate = max(0, health.success_rate - 0.05)
        if health.consecutive_failures >= 3:
            health.status = RouteStatus.OFFLINE
        elif health.consecutive_failures >= 1:
            health.status = RouteStatus.DEGRADED
        health.last_check = time.time()

    def heal_bridge(self, bridge_name: str) -> None:
        health = self.bridges.get(bridge_name)
        if health:
            health.status = RouteStatus.HEALTHY
            health.consecutive_failures = 0
            health.last_check = time.time()

    def stats(self) -> dict:
        return {
            "total_bridges": len(self.bridges),
            "healthy_bridges": sum(1 for b in self.bridges.values() if b.status == RouteStatus.HEALTHY),
            "total_routes": len(self.routes),
            "total_quotes": len(self.quotes),
            "total_executed": len(self.executed),
            "chains": list({r.source_chain for r in self.routes} | {r.dest_chain for r in self.routes}),
        }
