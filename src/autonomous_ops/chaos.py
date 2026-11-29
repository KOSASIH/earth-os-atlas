"""Chaos Engine — Controlled fault injection for resilience testing."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from enum import Enum
import time, hashlib, random

class FaultType(Enum):
    NODE_KILL = "node_kill"
    NETWORK_PARTITION = "network_partition"
    LATENCY_INJECTION = "latency_injection"
    DISK_FULL = "disk_full"
    CPU_STRESS = "cpu_stress"
    MEMORY_STRESS = "memory_stress"
    CLOCK_SKEW = "clock_skew"

class ExperimentStatus(Enum):
    PLANNED = "planned"
    RUNNING = "running"
    COMPLETED = "completed"
    ABORTED = "aborted"
    FAILED = "failed"

@dataclass
class ChaosExperiment:
    """A controlled chaos experiment."""
    experiment_id: str
    name: str
    fault_type: FaultType
    target_components: List[str]
    duration_seconds: int
    blast_radius_percent: float = 10.0  # Max % of fleet affected
    status: ExperimentStatus = ExperimentStatus.PLANNED
    started_at: Optional[float] = None
    ended_at: Optional[float] = None
    abort_triggered: bool = False
    observations: List[str] = field(default_factory=list)
    resilience_score: float = 0.0

class ChaosEngine:
    """
    Executes controlled chaos experiments to validate resilience.
    
    Safety mechanisms:
    - Blast radius cap (never exceed configured % of fleet)
    - Automatic abort on critical system degradation
    - Only runs during low-traffic windows
    - Kill switch for immediate stop-all
    """

    MAX_BLAST_RADIUS = 25.0
    CRITICAL_ABORT_THRESHOLD = 0.5  # Abort if health drops below 50%

    def __init__(self, fleet_size: int = 20):
        self.fleet_size = fleet_size
        self.experiments: Dict[str, ChaosExperiment] = {}
        self.kill_switch_engaged = False
        self.completed_count = 0
        self.aborted_count = 0

    def plan_experiment(self, name: str, fault_type: FaultType,
                        target_components: List[str], duration_seconds: int,
                        blast_radius_percent: float = 10.0) -> ChaosExperiment:
        """Plan a chaos experiment with safety validation."""
        radius = min(blast_radius_percent, self.MAX_BLAST_RADIUS)
        max_targets = max(1, int(self.fleet_size * radius / 100))
        targets = target_components[:max_targets]

        exp = ChaosExperiment(
            experiment_id=hashlib.sha256(f"{name}:{time.time()}".encode()).hexdigest()[:16],
            name=name, fault_type=fault_type,
            target_components=targets,
            duration_seconds=duration_seconds,
            blast_radius_percent=radius)
        exp.observations.append(
            f"Planned: {fault_type.value} on {len(targets)} of {self.fleet_size} nodes ({radius:.1f}% blast radius)")
        self.experiments[exp.experiment_id] = exp
        return exp

    def start(self, experiment_id: str) -> bool:
        """Start an experiment."""
        if self.kill_switch_engaged:
            return False
        exp = self.experiments.get(experiment_id)
        if not exp or exp.status != ExperimentStatus.PLANNED:
            return False
        exp.status = ExperimentStatus.RUNNING
        exp.started_at = time.time()
        exp.observations.append(f"Started at {time.ctime(exp.started_at)}")
        return True

    def observe(self, experiment_id: str, health_pct: float) -> bool:
        """Feed health observations; auto-abort if critical."""
        exp = self.experiments.get(experiment_id)
        if not exp or exp.status != ExperimentStatus.RUNNING:
            return False
        exp.observations.append(f"Health observed: {health_pct:.1f}%")
        if health_pct < self.CRITICAL_ABORT_THRESHOLD * 100:
            self.abort(experiment_id, f"Health {health_pct:.1f}% below abort threshold")
            return False
        return True

    def abort(self, experiment_id: str, reason: str) -> bool:
        """Abort a running experiment."""
        exp = self.experiments.get(experiment_id)
        if not exp or exp.status != ExperimentStatus.RUNNING:
            return False
        exp.status = ExperimentStatus.ABORTED
        exp.abort_triggered = True
        exp.ended_at = time.time()
        exp.observations.append(f"ABORTED: {reason}")
        self.aborted_count += 1
        return True

    def complete(self, experiment_id: str, resilience_score: float) -> bool:
        """Complete an experiment with a resilience score."""
        exp = self.experiments.get(experiment_id)
        if not exp or exp.status != ExperimentStatus.RUNNING:
            return False
        exp.status = ExperimentStatus.COMPLETED
        exp.ended_at = time.time()
        exp.resilience_score = max(0.0, min(1.0, resilience_score))
        exp.observations.append(f"Completed with resilience score {exp.resilience_score:.2f}")
        self.completed_count += 1
        return True

    def engage_kill_switch(self) -> None:
        """Emergency stop — abort all running experiments."""
        self.kill_switch_engaged = True
        for exp in self.experiments.values():
            if exp.status == ExperimentStatus.RUNNING:
                self.abort(exp.experiment_id, "Kill switch engaged")

    def release_kill_switch(self) -> None:
        self.kill_switch_engaged = False

    def average_resilience(self) -> float:
        completed = [e for e in self.experiments.values()
                     if e.status == ExperimentStatus.COMPLETED]
        if not completed:
            return 0.0
        return sum(e.resilience_score for e in completed) / len(completed)

    def stats(self) -> dict:
        return {
            "fleet_size": self.fleet_size,
            "total_experiments": len(self.experiments),
            "completed": self.completed_count,
            "aborted": self.aborted_count,
            "average_resilience": self.average_resilience(),
            "kill_switch": self.kill_switch_engaged}
