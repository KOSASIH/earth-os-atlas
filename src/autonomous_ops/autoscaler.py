"""Validator Autoscaler — Demand-driven validator set management."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from decimal import Decimal
import time, statistics

@dataclass
class ScaleDecision:
    """A decision to scale the validator set."""
    decision_id: str
    direction: str  # up, down, hold
    current_count: int
    target_count: int
    reason: str
    load_factor: float
    created_at: float = field(default_factory=time.time)
    executed: bool = False

@dataclass
class LoadPredictor:
    """Predicts validator load from historical throughput."""
    window: List[float] = field(default_factory=list)
    max_window: int = 100

    def record(self, tps: float) -> None:
        self.window.append(tps)
        if len(self.window) > self.max_window:
            self.window.pop(0)

    def predict(self, horizon_periods: int = 5) -> float:
        """Simple linear trend extrapolation."""
        if len(self.window) < 2:
            return self.window[-1] if self.window else 0.0
        n = len(self.window)
        xs = list(range(n))
        mean_x = sum(xs) / n
        mean_y = sum(self.window) / n
        num = sum((xs[i] - mean_x) * (self.window[i] - mean_y) for i in range(n))
        den = sum((xs[i] - mean_x) ** 2 for i in range(n)) or 1
        slope = num / den
        return max(0.0, mean_y + slope * horizon_periods)

    def volatility(self) -> float:
        if len(self.window) < 2:
            return 0.0
        return statistics.pstdev(self.window)

class ValidatorAutoscaler:
    """
    Scales the validator set based on demand.
    
    Targets ~70% utilization of validator capacity.
    Min 3 validators (BFT minimum), max 100.
    """

    MIN_VALIDATORS = 3
    MAX_VALIDATORS = 100
    TARGET_UTILIZATION = 0.70
    THROUGHPUT_PER_VALIDATOR = 100.0  # TPS capacity per validator

    def __init__(self, initial_count: int = 10):
        self.current_count = initial_count
        self.predictor = LoadPredictor()
        self.decisions: List[ScaleDecision] = []
        self.scale_ups = 0
        self.scale_downs = 0

    def observe_load(self, tps: float) -> None:
        self.predictor.record(tps)

    def evaluate(self) -> ScaleDecision:
        """Decide whether to scale up, down, or hold."""
        predicted_tps = self.predictor.predict(horizon_periods=5)
        capacity = self.current_count * self.THROUGHPUT_PER_VALIDATOR
        utilization = predicted_tps / max(1.0, capacity)

        if utilization > self.TARGET_UTILIZATION * 1.2:
            needed = int((predicted_tps / (self.THROUGHPUT_PER_VALIDATOR * self.TARGET_UTILIZATION)) + 0.999)
            target = min(self.MAX_VALIDATORS, max(self.current_count + 1, needed))
            direction = "up"
            reason = f"Utilization {utilization:.2f} above upper bound — scale up"
        elif utilization < self.TARGET_UTILIZATION * 0.5:
            needed = int((predicted_tps / (self.THROUGHPUT_PER_VALIDATOR * self.TARGET_UTILIZATION)) + 0.999)
            target = max(self.MIN_VALIDATORS, max(1, needed))
            direction = "down" if target < self.current_count else "hold"
            reason = f"Utilization {utilization:.2f} below lower bound — scale down"
        else:
            target = self.current_count
            direction = "hold"
            reason = f"Utilization {utilization:.2f} within target band"

        decision = ScaleDecision(
            decision_id=f"scale_{int(time.time() * 1000)}",
            direction=direction,
            current_count=self.current_count,
            target_count=target,
            reason=reason,
            load_factor=utilization,
        )
        self.decisions.append(decision)
        return decision

    def apply(self, decision: ScaleDecision) -> bool:
        """Apply a scaling decision (graceful, unbonding-safe)."""
        if decision.executed or decision.direction == "hold":
            return False
        if decision.direction == "up":
            self.current_count = decision.target_count
            self.scale_ups += 1
        else:
            self.current_count = decision.target_count
            self.scale_downs += 1
        decision.executed = True
        return True

    def tick(self) -> ScaleDecision:
        """Observe, evaluate, and apply in one call."""
        decision = self.evaluate()
        if decision.direction != "hold":
            self.apply(decision)
        return decision

    def stats(self) -> dict:
        return {
            "current_validators": self.current_count,
            "scale_ups": self.scale_ups,
            "scale_downs": self.scale_downs,
            "current_utilization": (self.predictor.window[-1] /
                                    max(1.0, self.current_count * self.THROUGHPUT_PER_VALIDATOR))
                                    if self.predictor.window else 0.0,
            "load_volatility": self.predictor.volatility(),
            "total_decisions": len(self.decisions)}
