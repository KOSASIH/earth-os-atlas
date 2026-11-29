"""Phase 19 integration tests."""
from src.autonomous_ops.self_healing import (SelfHealingController, HealthProbe,
                                            HealthState, Severity)
from src.autonomous_ops.autoscaler import ValidatorAutoscaler, LoadPredictor
from src.autonomous_ops.chaos import ChaosEngine, FaultType, ExperimentStatus
from src.autonomous_ops.predictive import (PredictiveMaintenance, NodeTelemetry)
from src.autonomous_ops.runbooks import RunbookEngine, Runbook, RunbookStep, StepStatus
import time

def test_health_probe():
    probe = HealthProbe("p1", "validator-1", "http", "http://localhost:9090/health",
                        failure_threshold=3)
    assert probe.last_state == HealthState.UNKNOWN
    assert probe.record(True) == HealthState.HEALTHY
    assert probe.record(False) == HealthState.DEGRADED
    assert probe.record(False) == HealthState.DEGRADED
    assert probe.record(False) == HealthState.UNHEALTHY
    assert probe.record(True) == HealthState.HEALTHY
    assert probe.consecutive_failures == 0

def test_self_healing_escalation():
    controller = SelfHealingController()
    controller.register_probe(HealthProbe("p1", "node-a", "http", "url", failure_threshold=1))

    # Initial failure
    controller.check_component("node-a", False)
    assert "node-a" in controller.unhealthy_components()

    # First remediation: restart
    a1 = controller.remediate("node-a", Severity.HIGH)
    assert a1.action_type == "restart"

    # Force a failure to escalate
    controller.remediate("node-a", Severity.CRITICAL)
    a2 = controller.remediate("node-a", Severity.CRITICAL)
    assert a2.action_type in ("failover", "scale", "alert")

    stats = controller.stats()
    assert stats["total_actions"] >= 2

def test_auto_heal_cycle():
    controller = SelfHealingController()
    for i in range(3):
        controller.register_probe(HealthProbe(f"p{i}", f"node-{i}", "http", "url", failure_threshold=1))
    # Fail two nodes
    controller.check_component("node-0", False)
    controller.check_component("node-1", False)
    controller.check_component("node-2", True)
    actions = controller.auto_heal_cycle()
    assert len(actions) == 2
    assert all(a.executed for a in actions)

def test_load_predictor():
    predictor = LoadPredictor()
    for tps in [100, 110, 120, 130, 140]:
        predictor.record(tps)
    predicted = predictor.predict(horizon_periods=5)
    assert predicted > 140  # Upward trend extrapolation
    assert predictor.volatility() > 0

def test_validator_autoscaler():
    scaler = ValidatorAutoscaler(initial_count=10)
    # Low load → may scale down
    for _ in range(5):
        scaler.observe_load(50.0)
    decision = scaler.tick()
    assert decision.direction in ("down", "hold")

    # High load → scale up
    scaler2 = ValidatorAutoscaler(initial_count=5)
    for _ in range(5):
        scaler2.observe_load(1000.0)
    decision2 = scaler2.tick()
    assert decision2.direction == "up"
    assert scaler2.current_count > 5
    assert scaler2.current_count <= ValidatorAutoscaler.MAX_VALIDATORS

def test_autoscaler_bounds():
    scaler = ValidatorAutoscaler(initial_count=95)
    for _ in range(10):
        scaler.observe_load(50000.0)  # Extreme load
    scaler.tick()
    assert scaler.current_count <= ValidatorAutoscaler.MAX_VALIDATORS

    scaler2 = ValidatorAutoscaler(initial_count=5)
    for _ in range(10):
        scaler2.observe_load(0.0)  # No load
    scaler2.tick()
    assert scaler2.current_count >= ValidatorAutoscaler.MIN_VALIDATORS

def test_chaos_experiment_lifecycle():
    engine = ChaosEngine(fleet_size=20)
    exp = engine.plan_experiment(
        "Node Kill Test", FaultType.NODE_KILL,
        [f"node-{i}" for i in range(10)],
        duration_seconds=60, blast_radius_percent=10.0)
    assert exp.status == ExperimentStatus.PLANNED
    assert len(exp.target_components) <= 2  # 10% of 20 = 2 nodes

    assert engine.start(exp.experiment_id) is True
    assert exp.status == ExperimentStatus.RUNNING

    # Healthy observations
    assert engine.observe(exp.experiment_id, 90.0) is True
    assert engine.complete(exp.experiment_id, 0.85) is True
    assert exp.status == ExperimentStatus.COMPLETED
    assert exp.resilience_score == 0.85
    assert engine.average_resilience() == 0.85

def test_chaos_auto_abort():
    engine = ChaosEngine(fleet_size=10)
    exp = engine.plan_experiment("Partition Test", FaultType.NETWORK_PARTITION,
                                 ["node-1", "node-2"], 60)
    engine.start(exp.experiment_id)
    # Critical health → auto-abort
    assert engine.observe(exp.experiment_id, 30.0) is False
    assert exp.status == ExperimentStatus.ABORTED
    assert exp.abort_triggered is True
    assert engine.aborted_count == 1

def test_chaos_kill_switch():
    engine = ChaosEngine(fleet_size=10)
    exp1 = engine.plan_experiment("Test 1", FaultType.CPU_STRESS, ["n1"], 60)
    exp2 = engine.plan_experiment("Test 2", FaultType.DISK_FULL, ["n2"], 60)
    engine.start(exp1.experiment_id)
    engine.start(exp2.experiment_id)
    engine.engage_kill_switch()
    assert engine.kill_switch_engaged is True
    assert exp1.status == ExperimentStatus.ABORTED
    assert exp2.status == ExperimentStatus.ABORTED
    # Cannot start new experiments
    assert engine.start(exp1.experiment_id) is False
    engine.release_kill_switch()
    assert engine.kill_switch_engaged is False

def test_predictive_maintenance():
    pm = PredictiveMaintenance()
    # Healthy node
    pm.record(NodeTelemetry("node-ok", cpu_percent=45, memory_percent=50,
                             disk_percent=40, network_mbps=100,
                             error_rate=0.001, uptime_hours=100))
    pred_ok = pm.predict("node-ok")
    assert pred_ok.probability < 0.3
    assert "Monitor" in pred_ok.recommended_action

    # Critical node
    pm.record(NodeTelemetry("node-bad", cpu_percent=95, memory_percent=97,
                             disk_percent=93, network_mbps=200,
                             error_rate=0.08, uptime_hours=900))
    pred_bad = pm.predict("node-bad")
    assert pred_bad.probability >= 0.8
    assert pred_bad.lead_time_hours == 2.0
    assert "Immediate" in pred_bad.recommended_action
    assert len(pred_bad.contributing_factors) >= 4

def test_maintenance_queue():
    pm = PredictiveMaintenance()
    pm.record(NodeTelemetry("n1", 95, 97, 93, 200, 0.08, 900))
    pm.record(NodeTelemetry("n2", 60, 70, 50, 100, 0.01, 200))
    queue = pm.maintenance_queue(within_hours=48)
    assert len(queue) >= 1
    assert queue[0].node_id == "n1"  # Sorted by probability

def test_runbook_execution():
    engine = RunbookEngine()
    assert len(engine.runbooks) >= 4

    trace = engine.execute("rb_validator_down", trigger="auto_health_check")
    assert trace is not None
    assert trace.steps_executed == 4
    assert trace.steps_failed == 0
    assert trace.rolled_back is False
    assert len(trace.log) >= 5

def test_runbook_approval_gate():
    engine = RunbookEngine()
    # Requires approval runbook without approval
    trace = engine.execute("rb_bridge_failover", trigger="health", approved=False)
    assert trace is not None
    assert len(engine.pending_approvals) == 1
    assert trace.steps_executed < 4  # Paused before completion

    # Approve and resume
    resumed = engine.approve(trace.trace_id)
    assert resumed is not None
    assert len(engine.pending_approvals) == 0

def test_runbook_matching():
    engine = RunbookEngine()
    matches = engine.matching_runbooks("disk_percent > 90")
    assert len(matches) == 1
    assert matches[0].runbook_id == "rb_disk_full"

def test_runbook_custom():
    engine = RunbookEngine()
    custom = Runbook(
        runbook_id="rb_custom",
        name="Custom Recovery",
        description="Test runbook",
        trigger_condition="custom_trigger",
        steps=[RunbookStep("s1", "Step one", "echo hello")])
    engine.register_runbook(custom)
    assert "rb_custom" in engine.runbooks
    trace = engine.execute("rb_custom", trigger="manual")
    assert trace.steps_executed == 1

if __name__ == "__main__":
    test_health_probe()
    test_self_healing_escalation()
    test_auto_heal_cycle()
    test_load_predictor()
    test_validator_autoscaler()
    test_autoscaler_bounds()
    test_chaos_experiment_lifecycle()
    test_chaos_auto_abort()
    test_chaos_kill_switch()
    test_predictive_maintenance()
    test_maintenance_queue()
    test_runbook_execution()
    test_runbook_approval_gate()
    test_runbook_matching()
    test_runbook_custom()
    print("All Phase 19 tests passed")
