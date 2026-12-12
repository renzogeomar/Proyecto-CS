"""Regresiones del cierre V2 sin inferencias ni conexión PostgreSQL."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    path = ROOT / "scripts/revision_v2" / f"{name}.py"
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def test_rejected_proposal_is_scored_but_never_accepted():
    scorer = module("pilot_scoring")
    run = json.loads((ROOT / "runs/revision-v2/piloto-real-1800/deepseek-standard-8192-single.json").read_text())["run"]
    expected = next(x["expected"] for x in json.loads((ROOT / "experiments/cases/reference.json").read_text())
                    if x["id"] == "matricula_universitaria")
    value = scorer.score_run(run, expected)
    assert value["proposal_status"] == "rejected_trace"
    assert value["formal_rejection"] and not value["accepted_design"] and not value["ddl_compiled"]
    assert value["fd"]["literal_precision"] == value["fd"]["entailment_precision"] == 1.0
    assert value["fd"]["literal_recall"] == value["fd"]["entailment_recall"] == 0.8
    assert value["fd"]["equivalent"] is False
    assert value["local_audit"]["valid_3nf"] is False
    assert value["local_audit"]["lossless_join"] is False


def test_output_limit_has_no_recoverable_proposal():
    scorer = module("pilot_scoring")
    run = json.loads((ROOT / "runs/revision-v2/piloto-real-1800/deepseek-standard-1536-single.json").read_text())["run"]
    value = scorer.score_run(run, {})
    assert value["proposal_status"] == "absent"
    assert value["fd"]["status"] == "reference_absent"
    assert not value["accepted_design"]


def test_candidate_matrix_is_blocked_and_balanced(monkeypatch, tmp_path):
    campaign = module("campaign_v2")
    ids = [f"case{i}" for i in range(6)]
    selection = tmp_path / "selection.json"
    selection.write_text(json.dumps({"selection": {"six": ids}}))
    schemas = tmp_path / "annotation.jsonl"
    schemas.write_text("fixture")
    monkeypatch.setattr(campaign, "load", lambda path: {x: {"question": x} for x in ids})
    plan = campaign.make_candidate(schemas, selection)
    assert plan["design_count"] == len(plan["slots"]) == len({x["id"] for x in plan["slots"]}) == 144
    assert {x["options"]["seed"] for x in plan["slots"]} == {11, 42, 73}
    assert {x["mode"] for x in plan["slots"]} == {"single", "multi"}
    assert {x["configuration"] for x in plan["slots"]} == set(campaign.MODELS)
    with pytest.raises(ValueError, match="bloqueado"):
        campaign.validate_ready(plan, tmp_path / "approval.json", schemas, tmp_path)


def test_raw_uuid_fixture_matches_accepted_ddl():
    from modelador.adapters.postgres import ddl_statements

    ddl = (ROOT / "runs/revision-v2/raw-ddl-1800-v1/deepseek-raw-prefill-1536-single.sql").read_text()
    fixture = json.loads((ROOT / "experiments/revision_v2/sql_fixtures_raw_uuid.json").read_text())
    assert len(ddl_statements(ddl)) >= 4
    assert {x["table"] for x in fixture} == {"students", "professors", "courses", "enrollments"}
    assert {x["expected_sqlstate"] for x in fixture} == {None, "23502", "23503", "23505"}
    assert all("00000000-0000-4000-8000-" in str(x["values"]) for x in fixture)


def test_ablation_branches_receive_frozen_inferred_fds_only():
    ablation = module("table_ablation_v2")
    record = json.loads((ROOT / "runs/revision-v2/piloto-real-1800/deepseek-raw-prefill-1536-single.json").read_text())
    prompts = []

    def fake(system, prompt, schema):
        prompts.append((system, json.loads(prompt), schema))
        return {"tables": record["run"]["artifact"]["tables"]}

    result = ablation.run_pair(record, fake)
    assert result["status"] == "evaluable" and result["llm_call_count"] == 1
    assert result["pair"]["proposal"]["status"] == result["pair"]["synthesis"]["status"] == "evaluable"
    assert set(prompts[0][1]) == {"attributes", "functional_dependencies"}
    assert "requirements" not in prompts[0][1] and "expected" not in prompts[0][1]


def test_explicit_fk_evaluation_keeps_two_roles_to_same_target():
    from modelador.evaluation_v2 import evaluate_foreign_keys_explicit

    tables = [{"name": "person", "columns": ["person_id"], "primary_key": ["person_id"]},
              {"name": "event", "columns": ["event_id", "driver_id", "user_id"], "primary_key": ["event_id"]}]
    reference = [{"source_key": ["event_id"], "target_key": ["person_id"],
                  "source_columns": [field], "target_columns": ["person_id"], "role": role}
                 for field, role in (("driver_id", "driver"), ("user_id", "user"))]
    prediction = [{"source_table": "event", "columns": [field], "target_table": "person",
                   "referenced_columns": ["person_id"]} for field in ("driver_id", "user_id")]
    result = evaluate_foreign_keys_explicit(reference, prediction, tables)
    assert result["status"] == "evaluable" and result["tp"] == 2 and result["exact"]
    assert evaluate_foreign_keys_explicit(reference, prediction[:1], tables)["recall"] == 0.5


def test_pk_and_attribute_metrics_are_separate_from_acceptance():
    scorer = module("pilot_scoring")
    run = json.loads((ROOT / "runs/revision-v2/piloto-real-1800/deepseek-standard-8192-single.json").read_text())["run"]
    expected = next(x["expected"] for x in json.loads((ROOT / "experiments/cases/reference.json").read_text())
                    if x["id"] == "matricula_universitaria")
    expected["expected_primary_keys"] = [["student_id"], ["course_id"], ["professor_id"],
                                         ["student_id", "course_id"]]
    result = scorer.score_run(run, expected)
    assert result["pk"]["status"] == "evaluable" and result["pk"]["exact"]
    assert result["attribute_precision"] == result["attribute_coverage"] == 1.0
    assert not result["accepted_design"]
