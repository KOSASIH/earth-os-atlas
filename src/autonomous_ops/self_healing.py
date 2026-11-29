"""Self-Healing Controller — Automatic failure detection and remediation."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Callable
from enum import Enum
import time, hashlib

class HealthState(Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"

class Severity(Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

@dataclass
class HealthProbe:
    """A health check applied to a component."""
    probe_id: str
    component: str
    probe_type: str  # http, tcp, exec, metric
    target: str
    interval_seconds: int = 30
    timeout_seconds: int = 5
    failure_threshold: int = 3
    consecutive_failures: int = 0
    last_check: float = 0
    last_state: HealthState = HealthState.UNKNOWN

    def record(self, success: bool) -> HealthState:
        self.last_check = time.time()
        if success:
            self.consecutive_failures = 0
            self.last_state = HealthState.HEALTHY
        else:
            self.consecutive_failures += 1
            if self.consecutive_failures >= self.failure_threshold:
                self.last_state = HealthState.UNHEALTHY
            else:
                self.last_state = HealthState.DEGRADED
        return self.last_state

@dataclass
class RemediationAction:
    """An automated remediation step."""
    action_id: str
    component: str
    action_type: str  # restart, failover, scale, drain, alert
    severity: Severity
    executed: bool = False
    succeeded: bool = False
    executed_at: Optional[float] = None
    details: str = ""

class SelfHealingController:
    """
    Detects component failures and executes remediation automatically.
    
    Escalation ladder:
    1. restart — cheapest, no state loss
    2. failover — switch to replica
    3. scale — add capacity
    4. alert — human intervention required
    """

    ESCALATION_LADDER = ["restart", "failover", "scale", "alert"]

    def __init__(self):
        self.probes: Dict[str, HealthProbe] = {}
        self.actions: List[RemediationAction] = []
        self.escalation_level: Dict[str, int] = {}  # component -> ladder index
        self.remediations_succeeded = 0
        self.remediations_failed = 0

    def register_probe(self, probe: HealthProbe) -> None:
        self.probes[probe.probe_id] = probe

    def check_component(self, component: str, success: bool) -> HealthState:
        """Record a health check result for a component."""
        matching = [p for p in self.probes.values() if p.component == component]
        if not matching:
            return HealthState.UNKNOWN
        state = HealthState.HEALTHY
        for probe in matching:
            s = probe.record(success)
            if s == HealthState.UNHEALTHY or (s == HealthState.DEGRADED and state == HealthState.HEALTHY):
                state = s
        return state

    def remediate(self, component: str, severity: Severity = Severity.MEDIUM) -> Optional[RemediationAction]:
        """Execute the next remediation step for a failing component."""
        level = self.escalation_level.get(component, 0)
        if level >= len(self.ESCALATION_LADDER):
            return None

        action_type = self.ESCALATION_LADDER[level]
        action = RemediationAction(
            action_id=hashlib.sha256(f"{component}:{action_type}:{time.time()}".encode()).hexdigest()[:16],
            component=component,
            action_type=action_type,
            severity=severity,
        )

        # Simulate execution (production: call orchestration API)
        action.executed = True
        action.executed_at = time.time()
        action.succeeded = severity != Severity.CRITICAL or action_type != "restart"
        action.details = f"Executed {action_type} on {component}"

        if action.succeeded:
            self.remediations_succeeded += 1
            self.escalation_level[component] = 0  # Reset ladder on success
        else:
            self.remediations_failed += 1
            self.escalation_level[component] = level + 1  # Escalate

        self.actions.append(action)
        return action

    def auto_heal_cycle(self) -> List[RemediationAction]:
        """Run one autonomous healing pass over all unhealthy components."""
        executed = []
        components = {p.component for p in self.probes.values()}
        for component in components:
            states = [p.last_state for p in self.probes.values() if p.component == component]
            if HealthState.UNHEALTHY in states:
                action = self.remediate(component, Severity.HIGH)
                if action:
                    executed.append(action)
        return executed

    def unhealthy_components(self) -> List[str]:
        return [p.component for p in self.probes.values() if p.last_state == HealthState.UNHEALTHY]

    def stats(self) -> dict:
        return {
            "total_probes": len(self.probes),
            "unhealthy_components": len(set(self.unhealthy_components())),
            "total_actions": len(self.actions),
            "remediations_succeeded": self.remediations_succeeded,
            "remediations_failed": self.remediations_failed,
            "success_rate": (self.remediations_succeeded /
                             max(1, self.remediations_succeeded + self.remediations_failed))}
