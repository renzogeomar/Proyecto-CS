import importlib.util
import json
import os
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest


def module(name):
    path = Path(__file__).resolve().parents[1] / "scripts/revision_v2" / f"{name}.py"
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def test_rschema_selection_is_nested_and_records_actual_universe():
    m = module("select_rschema")
    schema = {str(i): {"id": str(i), "question": "Example", "answer": {
        "a": {"Attributes": ["id", "name"], "Primary key": ["id"], "Foreign key": {"id": {"b": "id"}}},
        "b": {"Attributes": ["id"], "Primary key": ["id"], "Foreign key": {}}}} for i in range(15)}
    ddl = {key: {"id": key, "question": "Example", "domain": "test"} for key in schema}
    candidates, excluded = m.inspect(schema, ddl)
    assert not excluded and candidates[0]["attribute_universe"] == 3
    selection = m.select(candidates)
    assert selection["six"] == selection["twelve"][:6]
    ddl["1"]["question"] = "Changed"
    assert any("question_mismatch" in x["reasons"] for x in m.inspect(schema, ddl)[1])


def test_monitor_real_process_and_recycled_pid(monkeypatch):
    m = module("monitor_process")
    rows, previous, coverage = m.sample(os.getpid())
    assert rows and coverage["processes"] >= 1
    assert rows[0]["rss_mib"] > 0
    assert rows[0]["cpu_percent_one_core"] is None
    monkeypatch.setattr(m, "tree", lambda pid: {pid: {"pid": pid, "ppid": 1, "start_ticks": 999999,
                           "cpu_ticks": 1, "rss_mib": 1, "uss_mib": None}})
    recycled, _, _ = m.sample(os.getpid(), previous)
    assert recycled[0]["cpu_percent_one_core"] is None


def test_sql_rejects_unsafe_destinations_and_unapproved_ddl():
    m = module("sql_data_checks")
    for dsn in ("postgresql://user:pass@localhost/modelador_revision_v2_lab", "postgresql://remote/x",
                "modelador_app_dev", "postgresql:///postgres",
                "postgresql:///modelador_revision_v2_lab?host=remote", "postgresql:///modelador_revision_v2_lab#fragment",
                "dbname=modelador_revision_v2_lab host=remote"):
        with pytest.raises(ValueError):
            m.validate_dsn(dsn)
    assert m.validate_dsn("postgresql:///modelador_revision_v2_lab")
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setenv("PGHOST", "remote")
    with pytest.raises(ValueError):
        m.connection_kwargs("modelador_revision_v2_lab")
    monkeypatch.undo()
    with pytest.raises(ValueError):
        m.run_checks("modelador_revision_v2_lab", "DROP TABLE users;", [])


def test_orchestrator_dry_run_resume_and_no_overwrite():
    m = module("orchestrate")
    plan = {"kind": "deepseek_pilot", "slots": [{"id": "case-1", "prompt_tokens": 200,
        "margin_tokens": 128, "run_output_budget": 1536, "input_sha256": "abc", "model_digest": "sha256:123",
        "options": {"num_ctx": 4096, "num_predict": 1536}}]}
    output = Path("runs/revision-v2") / f"orchestrator-test-{uuid4().hex}"
    assert m.execute(plan, output)["status"] == "dry_run"
    calls = []
    def fake(slot):
        calls.append(slot["id"])
        return {"status": "simulated"}
    m.execute(plan, output, fake, dry_run=False)
    m.execute(plan, output, fake, dry_run=False)
    assert calls == ["case-1"]
    assert json.loads((output / "case-1.json").read_text())["response"]["status"] == "simulated"
    changed = json.loads(json.dumps(plan))
    changed["slots"][0]["input_sha256"] = "changed"
    with pytest.raises(ValueError):
        m.execute(changed, output, fake, dry_run=False)


def test_quality_aggregate_marks_discordance():
    m = module("aggregate_quality")
    common = {"repetition": "1", "configuration": "qwen4b", "profile": "", "case": "example",
              "mode": "single", "seed": "42", "integral_success_v1": "True", "fd_equivalent_v2": "True",
              "fk_exact_v2": "True", "fd_status_v2": "evaluable", "fk_status_v2": "evaluable",
              "evidence": "a", "run_id": "1"}
    rows = m.aggregate([common, common | {"run_id": "2", "integral_success_v1": "False"}])
    assert len(rows) == 1 and rows[0]["concordant"] is False
    assert rows[0]["integral_success_v1"] == "discordant"


def test_pilot_plan_rejects_examples_and_checks_real_metadata(monkeypatch):
    m = module("pilot_ollama")
    with pytest.raises(ValueError):
        m.build_plan(digest="EXAMPLE_NOT_VERIFIED")
    digest = "a" * 64
    monkeypatch.setattr(m, "local_json", lambda path: {"version": "test"} if path == "/api/version" else
                        {"models": [{"name": "deepseek-r1:8b", "digest": digest}]})
    monkeypatch.setattr(m, "provenance", lambda: {"evaluator_version": "2.0.0", "dirty": True})
    plan = m.build_plan(digest=digest)
    assert len(plan["slots"]) == 4
    m.check_plan(plan)
    plan["slots"][0]["model_digest"] = "EXAMPLE_NOT_VERIFIED"
    with pytest.raises(ValueError):
        m.check_plan(plan)


def test_aggregate_real_archive_has_two_denominators():
    m = module("aggregate_quality")
    root = Path(__file__).resolve().parents[1]
    import csv
    with (root / "runs/revision-v2/reanalisis-v1/resultados_por_ejecucion.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    grouped = m.aggregate(rows, root=root)
    distinct = m.aggregate(rows, root=root, collapse_repetition=True)
    assert len(grouped) == 36 and len(distinct) == 24
    assert all(x["concordant"] and x["artifact_identity"] for x in grouped + distinct)


def test_pilot_provider_simulated_records_and_resumes(tmp_path, monkeypatch):
    m = module("pilot_ollama")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import measure_ollama
    monkeypatch.setattr(measure_ollama, "prepare_model", lambda client, thermal, metadata: metadata.update({"test": True}))
    monkeypatch.setattr(m, "Ollama", lambda **kwargs: object())
    monkeypatch.setattr(m, "ollama_pid", lambda: 123)
    def fake_sample(pid, previous):
        time.sleep(0.01)
        return ([{"pid": pid}], {}, {})
    monkeypatch.setattr(m, "sample", fake_sample)
    slot = {"id": "simulated", "case": "matricula_universitaria", "model": "deepseek-r1:8b",
            "profile": "standard", "thermal": "cold", "options": {"num_ctx": 16384,
            "num_predict": 1536, "temperature": 0.2, "top_p": 0.9, "seed": 42,
            "timeout_seconds": 600, "json_retries": 0}, "run_output_budget": 3072}
    calls = []
    def provider(received, client):
        calls.append(received["id"])
        return {"status": "error", "error_code": "simulated_failure"}
    assert m.run_slot(slot, tmp_path, provider=provider) == "recorded"
    assert m.run_slot(slot, tmp_path, provider=provider) == "existing"
    record = json.loads((tmp_path / "simulated.json").read_text())
    assert calls == ["simulated"] and record["run"]["status"] == "error"
    assert (tmp_path / "simulated-resources.csv").exists()
