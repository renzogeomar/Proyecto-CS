"""Fase 06: reanálisis, referencias y límites sin inferencias ni PostgreSQL."""

import importlib.util
import json
import shutil
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from modelador.adapters.ollama_budget import (
    DESIGN_DEADLINE,
    DesignBudget,
    OllamaBudgetError,
)
from modelador.evaluation_v2 import compare_external

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/revision_v2"))


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/revision_v2" / f"{name}.py")
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def test_eight_records_and_cancelled_analyst_scored_without_acceptance():
    closure = module("close_complementary_v2")
    root = ROOT / "runs/revision-v2"
    records = []
    for folder in closure.FOLDERS:
        for path in (root / folder).glob("viabilidad-*.json"):
            if "-started" not in path.stem and "-monitor-health" not in path.stem and "-incidence" not in path.stem:
                records.append((path, json.loads(path.read_text())))
    assert len(records) == 8
    by_origin = {p.parent.name: r for p, r in records if r["slot"]["id"] == closure.ORDER[4]}
    assert {x[-2:] for x in by_origin} == {"v2", "v3", "v4"}
    ref = next(x["expected"] for x in json.loads((ROOT / "experiments/cases/reference.json").read_text())
               if x["id"] == "matricula_universitaria")
    scorer = module("pilot_scoring")
    partial = scorer.score_run(by_origin["piloto-complementario-real-local-v2"]["run"], ref)
    assert partial["proposal_status"] == "analyst_only" and partial["extraction_status"] == "evaluable"
    assert not partial["accepted_design"] and not partial["ddl_compiled"]
    assert partial["fd"]["literal_precision"] == partial["fd"]["literal_recall"] == 1.0
    assert partial["fd"]["equivalent"]
    assert closure.classify(by_origin["piloto-complementario-real-local-v2"]) == "manual_cancel"
    assert closure.classify(by_origin["piloto-complementario-real-local-v3"]) == "automatic_monitor_swap"
    assert closure.classify(by_origin["piloto-complementario-real-local-v4"]) == "accepted"


def test_six_ddl_fixtures_have_five_hashes_and_no_claim_of_postgres_success():
    extractor = module("extract_complementary_ddl_v2")
    from modelador.adapters.postgres import ddl_statements
    root = ROOT / "runs/revision-v2/piloto-complementario-ddl-v1"
    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["accepted_designs"] == 6 and manifest["distinct_ddl"] == 5
    assert manifest["postgres_status"] == "not_executed"
    hashes = {row["slot"]: row["ddl_sha256"] for row in manifest["rows"]}
    assert hashes["viabilidad-qwen9b-multi-42"] == hashes["viabilidad-deepseek-raw-multi-42"]
    for row in manifest["rows"]:
        ddl = (root / f"{row['slot']}.sql").read_text()
        operations = json.loads((root / f"{row['slot']}-operations.json").read_text())
        assert len(ddl_statements(ddl)) >= 4
        assert row["compiled_fk_matches_derived"] and row["alternative_unique_count"] == 0
        assert {op["expected_sqlstate"] for op in operations} >= {None, "23505", "23503", "23502"}
        assert any(op["expected_sqlstate"] == "23505" and len(op["values"]) == 3 for op in operations)
        assert len(extractor.fixture(json.loads((ROOT / row["source"]).read_text())["run"]["artifact"])) == len(operations)


def test_references_are_private_drafts_and_role_aliases_are_not_collapsed():
    drafts = module("draft_references_v2")
    records = [drafts.build(case) for case in drafts.EVIDENCE]
    assert len(records) == 6 and all(x["adjudication_status"] == "draft_pending_researcher_review" for x in records)
    assert sum(fk["role"] != "same_name_reference" for x in records for fk in x["expected_foreign_keys"]) == 5
    assert all(x["deterministic_audit"]["valid_3nf"] and x["deterministic_audit"]["lossless_join"] for x in records)
    assert all(x["researcher_decisions"]["approval"] is None for x in records)
    assert all(x["source_card_sha256"] for x in records)


def test_candidate_campaign_is_blocked_and_has_shared_global_deadline():
    campaign = module("campaign_v2")
    selection = ROOT / "runs/revision-v2/rschema-candidatos-v2/manifest.json"
    plan = campaign.make_candidate(None, selection)
    assert len(plan["slots"]) == 144 and plan["status"].startswith("blocked_")
    assert {x["design_timeout_seconds"] for x in plan["slots"]} == {1800}
    assert {x["run_output_budget"] for x in plan["slots"]} == {8192, 24576}
    pilot = module("pilot_ollama")
    multi = next(x for x in plan["slots"] if x["mode"] == "multi")
    with pilot.settings(multi):
        import os
        assert os.environ["OLLAMA_MAX_DESIGN_SECONDS"] == "1800"
        assert os.environ["OLLAMA_MAX_DESIGN_OUTPUT_TOKENS"] == "24576"
        budget = DesignBudget({"seconds": 1800, "calls": 3, "output_tokens": 24576})
        budget.started -= 1799.8
        _, remaining = budget.prepare(8192)
        assert 0 < remaining < 0.3
        budget.started -= 0.3
        with pytest.raises(OllamaBudgetError) as error:
            budget.prepare(8192)
        assert error.value.code == DESIGN_DEADLINE


def test_freeze_rejects_unreviewed_drafts_before_creating_output(tmp_path):
    freezer = module("freeze_references_v2")
    original = ROOT / "runs/revision-v2/referencias-candidatas-privadas-v1"
    selection = ROOT / "runs/revision-v2/rschema-candidatos-v2/manifest.json"
    decisions = tmp_path / "decisions.json"
    decisions.write_text(json.dumps({"researcher": "Investigador", "protocol_approved": True,
                                     "protocol_rationale": "Piloto revisado", "cases": {}}))
    with pytest.raises(ValueError, match="seis casos"):
        freezer.freeze(original, decisions, tmp_path / "annotation.jsonl", selection,
                       ROOT / "runs/revision-v2/freeze-test-never-created")


def test_external_comparison_requires_mapping_before_semantic_score():
    ref = {"attributes": ["entity_id", "entity_name"],
           "functional_dependencies": [{"determinant": ["entity_id"], "dependent": ["entity_name"]}],
           "expected_primary_keys": [["entity_id"]], "expected_foreign_keys": [], "expected_table_count": 1}
    proposal = {"analysis": {"attributes": ["item_id", "item_name"],
                             "functional_dependencies": [{"determinant": ["item_id"], "dependent": ["item_name"]}]},
                "tables": [{"name": "item", "columns": ["item_id", "item_name"], "primary_key": ["item_id"]}],
                "foreign_keys": []}
    pending = compare_external(ref, proposal)
    assert pending["semantic_status"] == "pending_researcher_alignment"
    assert pending["literal_fd"]["status"] == "universe_mismatch"
    score = compare_external(ref, proposal, {"item_id": "entity_id", "item_name": "entity_name"})
    assert score["semantic_fd"]["equivalent"] and score["pk"]["exact"] and score["fk"]["exact"]
    assert score["formal_audit"]["valid_3nf"] and score["reference_audit"]["valid_3nf"]
    assert score["postgres_status"] == "not_run"


def test_campaign_passes_only_requirement_to_provider_not_private_reference(monkeypatch):
    campaign = module("campaign_v2")
    selection = ROOT / "runs/revision-v2/rschema-candidatos-v2/manifest.json"
    plan = campaign.make_candidate(None, selection)
    slot = plan["slots"][0]
    private_ref = {"attributes": ["SECRET_REFERENCE_MARKER"], "functional_dependencies": []}
    seen = []
    monkeypatch.setattr(campaign, "validate_ready", lambda *args: {slot["case"]: private_ref})
    monkeypatch.setattr(campaign, "load", lambda *args: {slot["case"]: {"question": "Public requirement"}})
    monkeypatch.setattr(campaign, "baseline", lambda *args: {"status": "test_double"})
    plan["slots"][0]["input_sha256"] = __import__("hashlib").sha256(b"Public requirement").hexdigest()
    plan["reference_sha256"] = {slot["case"]: "test-double-hash"}

    monkeypatch.setattr(campaign, "check_monitor_preflight", lambda: {"status": "test_double"})

    def fake_run(current, output, *, requirements, expected, monitor_policy):
        assert monitor_policy == campaign.MONITOR_POLICY
        seen.append((requirements, expected))
        assert "SECRET_REFERENCE_MARKER" not in requirements
        return "deferred_test_double"

    monkeypatch.setattr(campaign, "run_slot", fake_run)
    output = ROOT / "runs/revision-v2" / f"phase06-no-leak-test-{uuid4().hex}"
    try:
        result = campaign.execute(plan, output, Path("unused"), Path("unused"), Path("unused"), selected_id=slot["id"])
        assert result == [(slot["id"], "deferred_test_double")]
        assert seen == [("Public requirement", private_ref)]
    finally:
        shutil.rmtree(output, ignore_errors=True)
