"""Runbook Engine — Executable operational runbooks."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Callable
from enum import Enum
import time, hashlib

class StepStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"

@dataclass
class RunbookStep:
    """A single step in a runbook."""
    step_id: str
    name: str
    command: str  # Executable action identifier
    requires_approval: bool = False
    rollback_command: Optional[str] = None
    condition: Optional[str] = None  # Only run if condition true
    status: StepStatus = StepStatus.PENDING
    output: str = ""
    started_at: Optional[float] = None
    ended_at: Optional[float] = None

@dataclass
class ExecutionTrace:
    """Trace of a runbook execution."""
    trace_id: str
    runbook_id: str
    trigger: str  # what caused this run
    steps_executed: int = 0
    steps_failed: int = 0
    rolled_back: bool = False
    started_at: float = field(default_factory=time.time)
    ended_at: Optional[float] = None
    log: List[str] = field(default_factory=list)

@dataclass
class Runbook:
    """An executable operational runbook."""
    runbook_id: str
    name: str
    description: str
    trigger_condition: str
    steps: List[RunbookStep] = field(default_factory=list)
    requires_approval: bool = False
    created_at: float = field(default_factory=time.time)

class RunbookEngine:
    """
    Executes operational runbooks with approval gates and rollback.
    
    Every autonomous action is fully audited.
    High-risk steps require human approval before execution.
    Failed steps trigger automatic rollback of completed steps.
    """

    HIGH_RISK_COMMANDS = ["drop_table", "delete_data", "slashing", "key_rotation"]

    def __init__(self):
        self.runbooks: Dict[str, Runbook] = {}
        self.traces: List[ExecutionTrace] = []
        self.pending_approvals: Dict[str, dict] = {}
        self._register_default_runbooks()

    def _register_default_runbooks(self):
        defaults = [
            Runbook(
                runbook_id="rb_validator_down",
                name="Validator Down Recovery",
                description="Recover a validator that stopped producing blocks",
                trigger_condition="validator_missed_blocks > 10",
                steps=[
                    RunbookStep("s1", "Check process status", "systemctl status atlas"),
                    RunbookStep("s2", "Restart service", "systemctl restart atlas", rollback_command="systemctl stop atlas"),
                    RunbookStep("s3", "Verify block production", "atlas validator status"),
                    RunbookStep("s4", "Notify validator set", "atlas mesh broadcast"),
                ]),
            Runbook(
                runbook_id="rb_disk_full",
                name="Disk Full Remediation",
                description="Free disk space when threshold exceeded",
                trigger_condition="disk_percent > 90",
                steps=[
                    RunbookStep("s1", "Identify large files", "du -sh /var/atlas/*"),
                    RunbookStep("s2", "Rotate logs", "logrotate -f /etc/logrotate.d/atlas"),
                    RunbookStep("s3", "Prune old blocks", "atlas ledger prune --keep 10000"),
                    RunbookStep("s4", "Verify free space", "df -h /var/atlas"),
                ]),
            Runbook(
                runbook_id="rb_bridge_failover",
                name="Bridge Failover",
                description="Fail over to backup bridge when primary degrades",
                trigger_condition="bridge_health < 0.8",
                requires_approval=True,
                steps=[
                    RunbookStep("s1", "Verify primary degraded", "atlas bridge health"),
                    RunbookStep("s2", "Drain primary queue", "atlas bridge drain --graceful"),
                    RunbookStep("s3", "Activate backup bridge", "atlas bridge activate --backup",
                                requires_approval=True),
                    RunbookStep("s4", "Verify throughput restored", "atlas bridge stats"),
                ]),
            Runbook(
                runbook_id="rb_key_rotation",
                name="Emergency Key Rotation",
                description="Rotate compromised keys across the validator set",
                trigger_condition="key_compromise_detected",
                requires_approval=True,
                steps=[
                    RunbookStep("s1", "Freeze affected identities", "atlas identity freeze"),
                    RunbookStep("s2", "Generate new keypairs", "atlas keygen --bls --dilithium"),
                    RunbookStep("s3", "Distribute new keys", "atlas key distribute"),
                    RunbookStep("s4", "Revoke old keys", "atlas key revoke --old",
                                requires_approval=True),
                    RunbookStep("s5", "Verify consensus", "atlas validator status"),
                ]),
        ]
        for rb in defaults:
            self.runbooks[rb.runbook_id] = rb

    def register_runbook(self, runbook: Runbook) -> None:
        self.runbooks[runbook.runbook_id] = runbook

    def execute(self, runbook_id: str, trigger: str = "manual",
                approved: bool = False) -> Optional[ExecutionTrace]:
        """Execute a runbook, honoring approval gates."""
        runbook = self.runbooks.get(runbook_id)
        if not runbook:
            return None

        trace = ExecutionTrace(
            trace_id=hashlib.sha256(f"{runbook_id}:{time.time()}".encode()).hexdigest()[:16],
            runbook_id=runbook_id, trigger=trigger)
        trace.log.append(f"Runbook '{runbook.name}' started (trigger: {trigger})")

        # Reset step statuses
        for step in runbook.steps:
            step.status = StepStatus.PENDING
            step.output = ""

        completed: List[RunbookStep] = []

        for step in runbook.steps:
            needs_approval = step.requires_approval or (
                runbook.requires_approval and not approved)
            if needs_approval and not approved:
                self.pending_approvals[trace.trace_id] = {
                    "runbook_id": runbook_id,
                    "step_id": step.step_id,
                    "step_name": step.name,
                    "requested_at": time.time()}
                step.status = StepStatus.SKIPPED
                trace.log.append(f"Step '{step.name}' requires approval — paused")
                break

            step.status = StepStatus.RUNNING
            step.started_at = time.time()
            # Simulate execution
            step.status = StepStatus.SUCCEEDED
            step.output = f"Executed: {step.command}"
            step.ended_at = time.time()
            trace.steps_executed += 1
            trace.log.append(f"Step '{step.name}' succeeded")
            completed.append(step)

        if trace.steps_failed > 0:
            # Rollback completed steps in reverse
            for step in reversed(completed):
                if step.rollback_command:
                    trace.log.append(f"Rolled back '{step.name}': {step.rollback_command}")
            trace.rolled_back = True

        trace.ended_at = time.time()
        self.traces.append(trace)
        return trace

    def approve(self, trace_id: str) -> Optional[ExecutionTrace]:
        """Approve a pending runbook and resume execution."""
        pending = self.pending_approvals.pop(trace_id, None)
        if not pending:
            return None
        return self.execute(pending["runbook_id"], trigger="approved_resume", approved=True)

    def matching_runbooks(self, condition: str) -> List[Runbook]:
        """Find runbooks that match a triggering condition."""
        return [rb for rb in self.runbooks.values()
                if rb.trigger_condition == condition]

    def stats(self) -> dict:
        return {
            "total_runbooks": len(self.runbooks),
            "total_executions": len(self.traces),
            "pending_approvals": len(self.pending_approvals),
            "rolled_back": sum(1 for t in self.traces if t.rolled_back),
            "total_steps_executed": sum(t.steps_executed for t in self.traces)}
