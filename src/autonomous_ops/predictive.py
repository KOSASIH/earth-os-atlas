"""Predictive Maintenance — Failure prediction from node telemetry."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional
import statistics, time

@dataclass
class NodeTelemetry:
    """A telemetry sample from a node."""
    node_id: str
    cpu_percent: float
    memory_percent: float
    disk_percent: float
    network_mbps: float
    error_rate: float
    uptime_hours: float
    timestamp: float = field(default_factory=time.time)

@dataclass
class FailurePrediction:
    """A prediction of impending node failure."""
    prediction_id: str
    node_id: str
    probability: float  # 0-1
    lead_time_hours: float
    contributing_factors: List[str]
    recommended_action: str
    created_at: float = field(default_factory=time.time)

class PredictiveMaintenance:
    """
    Predicts node failures before they happen using telemetry trends.
    
    Signals:
    - Rising error rate → imminent failure
    - Disk > 90% → write failures
    - Memory > 95% → OOM kill risk
    - CPU sustained > 90% → thrashing
    - Uptime > 720h with no restart → memory leak suspicion
    """

    THRESHOLDS = {
        "disk_critical": 90.0,
        "memory_critical": 95.0,
        "cpu_critical": 90.0,
        "error_rate_critical": 0.05,
        "uptime_suspicious_hours": 720.0,
    }

    def __init__(self):
        self.telemetry: Dict[str, List[NodeTelemetry]] = {}
        self.predictions: List[FailurePrediction] = []
        self.max_history = 100

    def record(self, sample: NodeTelemetry) -> None:
        history = self.telemetry.setdefault(sample.node_id, [])
        history.append(sample)
        if len(history) > self.max_history:
            history.pop(0)

    def predict(self, node_id: str) -> Optional[FailurePrediction]:
        """Predict failure probability for a node."""
        history = self.telemetry.get(node_id)
        if not history:
            return None
        latest = history[-1]
        factors: List[str] = []
        score = 0.0

        if latest.disk_percent >= self.THRESHOLDS["disk_critical"]:
            factors.append(f"Disk at {latest.disk_percent:.1f}% (critical)")
            score += 0.35
        if latest.memory_percent >= self.THRESHOLDS["memory_critical"]:
            factors.append(f"Memory at {latest.memory_percent:.1f}% (OOM risk)")
            score += 0.30
        if latest.cpu_percent >= self.THRESHOLDS["cpu_critical"]:
            factors.append(f"CPU at {latest.cpu_percent:.1f}% (thrashing)")
            score += 0.20
        if latest.error_rate >= self.THRESHOLDS["error_rate_critical"]:
            factors.append(f"Error rate {latest.error_rate:.3f} elevated")
            score += 0.25
        if latest.uptime_hours >= self.THRESHOLDS["uptime_suspicious_hours"]:
            factors.append(f"Uptime {latest.uptime_hours:.0f}h — possible memory leak")
            score += 0.10

        # Trend analysis: rising error rate over samples
        if len(history) >= 3:
            recent_errors = [s.error_rate for s in history[-3:]]
            if recent_errors[-1] > recent_errors[0] * 1.5 and recent_errors[-1] > 0.01:
                factors.append("Error rate trending upward")
                score += 0.15

        probability = min(1.0, score)

        # Lead time: higher probability → shorter time to failure
        if probability >= 0.8:
            lead_time = 2.0
            action = "Immediate drain and replace"
        elif probability >= 0.5:
            lead_time = 12.0
            action = "Schedule maintenance within 12 hours"
        elif probability >= 0.3:
            lead_time = 48.0
            action = "Schedule maintenance within 2 days"
        else:
            lead_time = 168.0
            action = "Monitor — no action needed"

        prediction = FailurePrediction(
            prediction_id=f"pred_{node_id}_{int(time.time())}",
            node_id=node_id,
            probability=probability,
            lead_time_hours=lead_time,
            contributing_factors=factors,
            recommended_action=action)
        self.predictions.append(prediction)
        return prediction

    def scan_all(self) -> List[FailurePrediction]:
        """Predict for all known nodes, returning only actionable ones."""
        results = []
        for node_id in self.telemetry:
            pred = self.predict(node_id)
            if pred and pred.probability >= 0.3:
                results.append(pred)
        return sorted(results, key=lambda p: p.probability, reverse=True)

    def maintenance_queue(self, within_hours: float = 48.0) -> List[FailurePrediction]:
        """Nodes needing maintenance within a window."""
        return [p for p in self.scan_all() if p.lead_time_hours <= within_hours]

    def stats(self) -> dict:
        return {
            "monitored_nodes": len(self.telemetry),
            "total_samples": sum(len(v) for v in self.telemetry.values()),
            "total_predictions": len(self.predictions),
            "high_risk_nodes": sum(1 for p in self.predictions[-50:] if p.probability >= 0.5)}
