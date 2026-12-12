"""Puertas y telemetría del piloto complementario, sin llamadas de inferencia."""

import importlib.util
import json
import shutil
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    path = ROOT / "scripts/revision_v2" / f"{name}.py"
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def output_dir():
    return ROOT / "runs/revision-v2" / f"piloto-complementario-real-test-{uuid4().hex}"


def test_exact_six_slots_and_budget_gate():
    m = module("complementary_pilot_v2")
    plan = m.make_plan()
    assert [x["id"] for x in plan["slots"]] == list(m.ORDER)
    assert plan["nominal_design_calls"] == 14 and plan["nominal_warmup_calls"] == 6
    assert not plan["scored_in_main_campaign"]
    assert m.check_plan(plan)["status"] == "verified_static_no_inference"
    for slot in plan["slots"]:
        assert slot["run_output_budget"] == (8192 if slot["mode"] == "single" else 24576)
        assert slot["thermal"] == "warm" and slot["options"] == {
            "num_ctx": 16384, "num_predict": 8192, "temperature": 0.2, "top_p": 0.9,
            "seed": 42, "timeout_seconds": 1800, "think": False, "json_retries": 0}
    plan["slots"][0]["options"]["num_ctx"] = 4096
    with pytest.raises(ValueError):
        m.check_plan(plan)


def test_execute_requires_authorization_and_resumes_without_new_call():
    m = module("complementary_pilot_v2")
    plan = m.make_plan()
    target = output_dir()
    calls = []

    def fake(slot, output, **kwargs):
        calls.append(slot["id"])
        (output / f"{slot['id']}.json").write_text(json.dumps({"slot": slot, "status": "recorded"}))
        return "recorded"

    try:
        with pytest.raises(ValueError, match="autorización"):
            m.execute_slot(plan, m.ORDER[0], target, runner=fake, verify_live=False)
        assert not target.exists()
        first = m.execute_slot(plan, m.ORDER[0], target, authorized=True, runner=fake, verify_live=False)
        second = m.execute_slot(plan, m.ORDER[0], target, authorized=True, runner=fake, verify_live=False)
        assert first["status"] == "recorded" and second["status"] == "existing"
        assert calls == [m.ORDER[0]]
        with pytest.raises(ValueError, match="fuera de los seis"):
            m.execute_slot(plan, "fuera", target, authorized=True, runner=fake, verify_live=False)
    finally:
        shutil.rmtree(target, ignore_errors=True)


def test_interruption_creates_incidence_and_blocks_same_slot_retry():
    m = module("complementary_pilot_v2")
    plan = m.make_plan()
    target = output_dir()

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    try:
        result = m.execute_slot(plan, m.ORDER[0], target, authorized=True, runner=interrupt, verify_live=False)
        assert result["status"] == "interrupted"
        incidence = json.loads(Path(result["incident"]).read_text())
        assert incidence["status"] == "interrupted" and incidence["slot"] == m.ORDER[0]
        with pytest.raises(ValueError, match="incidencia previa"):
            m.execute_slot(plan, m.ORDER[0], target, authorized=True, runner=interrupt, verify_live=False)
        assert len(list(target.glob(f"{m.ORDER[0]}-incidence-*.json"))) == 1
    finally:
        shutil.rmtree(target, ignore_errors=True)


def test_abrupt_exit_marker_blocks_duplicate_inference():
    m = module("complementary_pilot_v2")
    plan = m.make_plan()
    target = output_dir()
    calls = []
    try:
        target.mkdir(parents=True)
        (target / "plan.json").write_text(json.dumps(plan))
        (target / f"{m.ORDER[0]}-started.json").write_text('{"status":"started_no_result_yet"}')
        with pytest.raises(ValueError, match="interrumpido sin resultado"):
            m.execute_slot(plan, m.ORDER[0], target, authorized=True, verify_live=False,
                           runner=lambda *args, **kwargs: calls.append("infer"))
        assert not calls
    finally:
        shutil.rmtree(target, ignore_errors=True)


def test_live_check_uses_read_only_endpoints(monkeypatch):
    m = module("complementary_pilot_v2")
    plan = m.make_plan()
    calls = []
    digests = {x["model"]: x["model_digest"] for x in plan["slots"]}

    def read(path):
        calls.append(path)
        return {"/api/tags": {"models": [{"name": name, "digest": digest} for name, digest in digests.items()]},
                "/api/ps": {"models": []}, "/api/version": {"version": "test"}}[path]

    monkeypatch.setattr(m, "local_json", read)
    monkeypatch.setattr(m, "ollama_pid", lambda: 123)
    monkeypatch.setattr(m, "_memory_pressure", lambda: {"available_ram_mib": 5000, "swap_used_mib": 0})
    monkeypatch.setattr(m, "global_resources", lambda: {"vram_used_global_mib": 500,
                                                       "gpu_utilization_global_percent": 10})
    result = m.check_live(plan, m.ORDER[0])
    assert result["status"] == "verified_live_no_inference"
    assert calls == ["/api/tags", "/api/ps", "/api/version"]


def test_monitor_failure_is_recorded_before_provider(monkeypatch, tmp_path):
    m = module("pilot_ollama")
    sys.path.insert(0, str(ROOT / "scripts"))
    import measure_ollama

    plan = module("complementary_pilot_v2").make_plan()
    slot = plan["slots"][0]
    monkeypatch.setattr(m, "ollama_pid", lambda: 123)
    monkeypatch.setattr(m, "sample", lambda *args: (_ for _ in ()).throw(RuntimeError("monitor roto")))
    monkeypatch.setattr(measure_ollama, "prepare_model", lambda client, thermal, metadata: metadata.update({
        "warmup": {"done": True, "total_duration": 1000000000},
        "residents_before_benchmark": [{"digest": slot["model_digest"], "context_length": 16384}]}))
    monkeypatch.setattr(measure_ollama, "request_json", lambda client, path: {"models": [{
        "digest": slot["model_digest"], "context_length": 16384}]})
    calls = []
    result = m.run_slot(slot, tmp_path, provider=lambda *args: calls.append("inferred"),
                        monitor_policy=plan["monitor_policy"])
    record = json.loads((tmp_path / f"{slot['id']}.json").read_text())
    assert result == "recorded" and not calls
    assert record["status"] == "incidence" and record["error"].startswith("monitor_exception")
    assert record["effective"]["warmup_llm_calls"] == 1
    assert record["effective"]["ollama_limits"]["calls"] == 1
    assert record["monitor_health"]["cycles"] == 0


def test_estimate_without_six_slots_is_marked_partial(tmp_path):
    result = module("complementary_pilot_v2").estimate_duration(tmp_path)
    assert result["status"] == "partial_missing_complementary_slots"
    assert result["not_quality_results"]
    assert all(x["slot"].startswith("historical-") for x in result["observations"])


def test_record_separates_warmup_design_agents_and_context(monkeypatch, tmp_path):
    m = module("pilot_ollama")
    sys.path.insert(0, str(ROOT / "scripts"))
    import measure_ollama

    plan = module("complementary_pilot_v2").make_plan()
    slot = plan["slots"][0]
    monkeypatch.setattr(m, "ollama_pid", lambda: 123)
    monkeypatch.setattr(m, "sample", lambda *args: ([{
        "pid": 123, "rss_mib": 100, "ram_used_global_mib": 1000,
        "vram_used_global_mib": 500, "gpu_utilization_global_percent": 20}], {}, {"processes": 1}))
    monkeypatch.setattr(measure_ollama, "prepare_model", lambda client, thermal, metadata: metadata.update({
        "warmup": {"done": True, "total_duration": 2000000000, "load_duration": 500000000},
        "residents_before_benchmark": [{"digest": slot["model_digest"], "context_length": 16384}]}))
    monkeypatch.setattr(measure_ollama, "request_json", lambda client, path: {"models": [{
        "digest": slot["model_digest"], "context_length": 16384}]})
    run = {"status": "error", "mode": "single", "seconds": 1.25,
           "trace": [{"agent": "single", "attempt": 1, "status": "rejected", "seconds": 1.2,
                      "usage": {"done_reason": "stop", "prompt_eval_count": 200, "eval_count": 100},
                      "output": {"attributes": [], "functional_dependencies": []}}]}
    m.run_slot(slot, tmp_path, provider=lambda *args: run, monitor_policy=plan["monitor_policy"])
    record = json.loads((tmp_path / f"{slot['id']}.json").read_text())
    assert record["preparation_seconds"] >= 0 and record["design_seconds"] == 1.25
    assert record["total_seconds"] >= record["preparation_seconds"]
    assert record["agent_times"][0]["output_tokens"] == 100
    assert record["effective"]["warmup_llm_calls"] == 1
    assert record["effective"]["warmup_load_seconds_reported"] == 0.5
    assert record["effective"]["residents_after_design"][0]["context_length"] == 16384
    assert record["status"] == "recorded"
    health = json.loads((tmp_path / f"{slot['id']}-monitor-health.json").read_text())
    assert health["policy"] == plan["monitor_policy"] and health["cycles"]


def test_preparation_failure_keeps_partial_record(monkeypatch, tmp_path):
    m = module("pilot_ollama")
    sys.path.insert(0, str(ROOT / "scripts"))
    import measure_ollama

    plan = module("complementary_pilot_v2").make_plan()
    slot = plan["slots"][0]
    monkeypatch.setattr(m, "ollama_pid", lambda: 123)

    def fail(client, thermal, metadata):
        metadata["stage"] = "warmup"
        raise RuntimeError("sin memoria")

    monkeypatch.setattr(measure_ollama, "prepare_model", fail)
    with pytest.raises(RuntimeError, match="sin memoria"):
        m.run_slot(slot, tmp_path, monitor_policy=plan["monitor_policy"])
    record = json.loads((tmp_path / f"{slot['id']}.json").read_text())
    assert record["status"] == "incidence" and record["stage"] == "preparation"
    assert record["preparation"]["stage"] == "warmup"
    assert m.run_slot(slot, tmp_path, monitor_policy=plan["monitor_policy"]) == "existing"


def test_low_available_ram_stops_before_design(monkeypatch, tmp_path):
    m = module("pilot_ollama")
    sys.path.insert(0, str(ROOT / "scripts"))
    import measure_ollama

    plan = module("complementary_pilot_v2").make_plan()
    slot = plan["slots"][0]
    monkeypatch.setattr(m, "ollama_pid", lambda: 123)
    monkeypatch.setattr(m, "sample", lambda *args: ([{
        "pid": 123, "rss_mib": 100, "ram_used_global_mib": 1000,
        "vram_used_global_mib": 500, "gpu_utilization_global_percent": 20}], {}, {"processes": 1}))
    values = iter(({"available_ram_mib": 5000, "swap_used_mib": 0},
                   {"available_ram_mib": 512, "swap_used_mib": 0}))
    monkeypatch.setattr(m, "_memory_pressure", lambda: next(values))
    monkeypatch.setattr(measure_ollama, "prepare_model", lambda client, thermal, metadata: metadata.update({
        "warmup": {"done": True}, "residents_before_benchmark": [{
            "digest": slot["model_digest"], "context_length": 16384}]}))
    monkeypatch.setattr(measure_ollama, "request_json", lambda client, path: {"models": [{
        "digest": slot["model_digest"], "context_length": 16384}]})
    calls = []
    m.run_slot(slot, tmp_path, provider=lambda *args: calls.append("inferred"),
               monitor_policy=plan["monitor_policy"])
    record = json.loads((tmp_path / f"{slot['id']}.json").read_text())
    assert not calls and record["status"] == "incidence"
    assert record["error"] == "ram_available_below_threshold"


def test_sustained_swap_growth_is_recorded(monkeypatch, tmp_path):
    m = module("pilot_ollama")
    sys.path.insert(0, str(ROOT / "scripts"))
    import measure_ollama

    plan = module("complementary_pilot_v2").make_plan()
    slot = plan["slots"][0]
    monkeypatch.setattr(m, "ollama_pid", lambda: 123)
    monkeypatch.setattr(m, "sample", lambda *args: ([{
        "pid": 123, "rss_mib": 100, "ram_used_global_mib": 1000,
        "vram_used_global_mib": 500, "gpu_utilization_global_percent": 20}], {}, {"processes": 1}))
    calls = 0

    def memory():
        nonlocal calls
        calls += 1
        return {"available_ram_mib": 5000, "swap_used_mib": 0 if calls == 1 else 1024}

    monkeypatch.setattr(m, "_memory_pressure", memory)
    monkeypatch.setattr(measure_ollama, "prepare_model", lambda client, thermal, metadata: metadata.update({
        "warmup": {"done": True}, "residents_before_benchmark": [{
            "digest": slot["model_digest"], "context_length": 16384}]}))
    monkeypatch.setattr(measure_ollama, "request_json", lambda client, path: {"models": [{
        "digest": slot["model_digest"], "context_length": 16384}]})
    policy = {**plan["monitor_policy"], "consecutive_cycles": 2}
    m.run_slot(slot, tmp_path, provider=lambda *args: (time.sleep(0.7), {"status": "error"})[1],
               monitor_policy=policy)
    record = json.loads((tmp_path / f"{slot['id']}.json").read_text())
    assert record["status"] == "incidence" and record["error"] == "sustained_swap_pressure"
    health = json.loads((tmp_path / f"{slot['id']}-monitor-health.json").read_text())
    assert health["swap_baseline_mib"] == 0 and len(health["cycles"]) >= 2
