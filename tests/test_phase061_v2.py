"""Identidad semántica V2.1 y evaluación posterior, sin inferencia."""

import importlib.util
import json
import shutil
import sys
from pathlib import Path
from uuid import uuid4

import pytest

from modelador.evaluation_v2 import baseline, compare_external_v2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/revision_v2"))


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/revision_v2" / f"{name}.py")
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def test_construction_17_occurrences_15_semantic_attributes_and_three_tables():
    draft = module("draft_references_semantic_v2")
    ref = draft.build("67552f0a13602ec03b41a7dc")
    assert ref["physical_occurrence_count"] == 17
    assert ref["semantic_attribute_count"] == 15
    assert len(ref["deterministic_synthesis"]) == 3
    assert len(baseline(ref)["tables"]) == 3
    assert len(ref["published_primary_keys"]) == len(ref["local_candidate_keys"]) == 3
    assert ref["global_candidate_keys"] != [x["columns"] for x in ref["published_primary_keys"]]
    assert ref["adjudication_status"] == "draft_pending_researcher_review"
    occurrences = {(x["table"], x["column"]): x["semantic_id"] for x in ref["physical_attribute_occurrences"]}
    assert occurrences["Civil Engineering Project", "Project ID"] == occurrences[
        "Project Quality Inspection", "Project ID"]
    assert occurrences["Inspector", "Inspector ID"] == occurrences[
        "Project Quality Inspection", "Inspector ID"]
    assert ref["structural_alternative"].find("InspectionID") >= 0


def test_role_aliases_remain_distinct_but_fk_value_equality_is_recorded():
    draft = module("draft_references_semantic_v2")
    transport = draft.build("67552f0a13602ec03b41a8ff")
    occurrences = {(x["table"], x["column"]): x["semantic_id"] for x in transport["physical_attribute_occurrences"]}
    assert occurrences["Vehicle", "Driver ID"] != occurrences["Personnel", "Personnel ID"]
    assert occurrences["User Phone Table", "User ID"] != occurrences["Personnel", "Personnel ID"]
    aliases = [x for x in transport["expected_foreign_keys"] if x["role"] != "same_identifier_candidate"]
    assert len(aliases) == 2 and all(not x["identity_shared"] for x in aliases)
    assert all(x["value_equality"] == "foreign_key_on_non_null_value" for x in aliases)
    manufacturing = draft.build("67552f0a13602ec03b41a7c8")
    roles = {x["role"] for x in manufacturing["expected_foreign_keys"]}
    assert {"Producer Employee ID", "Salesperson Employee ID"} <= roles


def example():
    ref = {"reference_level": "semantic_v2", "attributes": ["entity_id", "entity_name", "event_date", "event_value"],
           "functional_dependencies": [
               {"determinant": ["entity_id"], "dependent": ["entity_name"]},
               {"determinant": ["entity_id", "event_date"], "dependent": ["event_value"]}],
           "published_schema": {"Parent": {}, "Event": {}},
           "published_primary_keys": [{"table": "Parent", "columns": ["entity_id"]},
                                      {"table": "Event", "columns": ["entity_id", "event_date"]}],
           "expected_foreign_keys": [{"source_table_original": "Event", "source_columns": ["entity_id"],
                                      "target_table_original": "Parent", "target_columns": ["entity_id"],
                                      "role": "same_identifier_candidate"}],
           "expected_table_count": 2}
    proposal = {"analysis": {"attributes": ["p_id", "p_name", "e_id", "e_date", "e_value"],
                             "functional_dependencies": [
                                 {"determinant": ["p_id"], "dependent": ["p_name"]},
                                 {"determinant": ["e_id", "e_date"], "dependent": ["e_value"]}]},
                "tables": [{"name": "parent", "columns": ["p_id", "p_name"], "primary_key": ["p_id"]},
                           {"name": "event", "columns": ["e_id", "e_date", "e_value"],
                            "primary_key": ["e_id", "e_date"]}],
                "foreign_keys": [{"source_table": "event", "columns": ["e_id"],
                                  "target_table": "parent", "referenced_columns": ["p_id"]}]}
    alignment = {"attributes": {"p_id": "entity_id", "p_name": "entity_name", "e_id": "entity_id",
                                "e_date": "event_date", "e_value": "event_value"},
                 "tables": {"parent": "Parent", "event": "Event"}}
    return ref, proposal, alignment


def test_repeated_representation_equivalent_after_explicit_alignment():
    ref, proposal, alignment = example()
    assert compare_external_v2(ref, proposal)["status"] == "pending_alignment"
    scored = compare_external_v2(ref, proposal, alignment)
    assert scored["status"] == "aligned_complete"
    assert scored["literal_fd"]["status"] == "universe_mismatch"
    assert scored["literal_cross_universe"]["literal_precision"] == 0.0
    assert scored["semantic_fd"]["equivalent"]
    assert scored["attributes"]["missing"] == scored["attributes"]["additional"] == []
    assert scored["attributes"]["repeated_representations"] == {"entity_id": ["e_id", "p_id"]}
    assert scored["attributes"]["mapped_occurrence_precision"] == scored["attributes"]["coverage"] == 1.0
    assert scored["pk"]["exact"] and scored["fk"]["exact"]
    assert scored["reference_audit"]["valid_3nf"] and scored["formal_audit"]["lossless_join"]


def test_missing_additional_and_pending_alignment_stay_separate():
    ref, proposal, alignment = example()
    del alignment["attributes"]["e_value"]
    pending = compare_external_v2(ref, proposal, alignment)
    assert pending["status"] == "pending_alignment"
    assert pending["attributes"]["unmapped_generated"] == ["e_value"]
    alignment["attributes"]["e_value"] = None
    partial = compare_external_v2(ref, proposal, alignment)
    assert partial["status"] == "pending_additional_support_review"
    assert partial["attributes"]["missing"] == ["event_value"]
    assert partial["attributes"]["additional"] == ["e_value"]
    assert partial["formal_audit"]["status"] == "pending_researcher_review_of_attribute_variation"
    assert partial["alternative_valid_design"] is None
    ref["question"] = "The operator has permissions and user role."
    alignment["additional_support"] = {"e_value": {"status": "supported_by_requirement", "quote": "permissions"}}
    supported = compare_external_v2(ref, proposal, alignment)
    assert supported["status"] == "aligned_with_variations"
    assert supported["attributes"]["additional_supported_by_requirement"] == ["e_value"]
    del alignment["tables"]["event"]
    assert compare_external_v2(ref, proposal, alignment)["tables"]["status"] == "pending_alignment"


def test_ambiguous_fk_roles_remain_pending_until_explicitly_aligned():
    ref, proposal, alignment = example()
    second = dict(ref["expected_foreign_keys"][0], role="second_role")
    ref["expected_foreign_keys"].append(second)
    pending = compare_external_v2(ref, proposal, alignment)
    assert pending["status"] == "pending_fk_alignment"
    assert pending["fk"]["status"] == "pending_alignment"
    alignment["fk_roles"] = ["same_identifier_candidate"]
    scored = compare_external_v2(ref, proposal, alignment)
    assert scored["fk"]["status"] == "evaluable" and scored["fk"]["fn"] == 1


def test_score_run_exposes_pending_semantic_evaluation_without_reference_in_prompt():
    scorer = module("pilot_scoring")
    ref, proposal, _ = example()
    run = {"status": "ok", "mode": "single", "artifact": {**proposal, "ddl": None}}
    result = scorer.score_run(run, ref)
    assert result["external_semantic"]["status"] == "pending_alignment"
    assert result["accepted_design"] and result["external_semantic"]["semantic_fd"]["status"] == "pending_alignment"


def test_block_transition_unloads_other_model_only_when_explicit(monkeypatch):
    measure = module("measure_ollama") if (ROOT / "scripts/revision_v2/measure_ollama.py").exists() else None
    if measure is None:
        import scripts.measure_ollama as measure
    calls = []
    residents = [[{"name": "other:4b", "digest": "old"}], [], [{"name": "wanted:4b", "digest": "new",
                                                                "context_length": 16384}]]

    def request(client, path, payload=None):
        calls.append((path, payload))
        if path == "/api/version":
            return {"version": "test"}
        if path == "/api/tags":
            return {"models": [{"name": "wanted:4b", "digest": "new", "size": 1}]}
        if path == "/api/ps":
            return {"models": residents.pop(0)}
        if payload and payload.get("keep_alive") == 0:
            return {"done": True}
        return {"done": True}

    monkeypatch.setattr(measure, "request_json", request)
    client = type("Client", (), {"model": "wanted:4b", "think": False,
                                  "options": {"num_ctx": 16384}, "context_length": 16384})()
    metadata = {}
    measure.prepare_model(client, "warm", metadata, allow_transition=True)
    assert len(metadata["unload"]) == 1
    assert metadata["unload"][0]["model"] == "other:4b"
    assert sum(path == "/api/chat" for path, _ in calls) == 2
    residents[:] = [[{"name": "other:4b", "digest": "old"}]]
    with pytest.raises(ValueError, match="otros modelos"):
        measure.prepare_model(client, "warm", {}, allow_transition=False)


def test_recalculation_detects_stale_semantic_identity_and_fk_mismatch():
    recalc = module("recalculate_reference_v2")
    draft = module("draft_references_semantic_v2")
    ref = draft.build("67552f0a13602ec03b41a7dc")
    assert recalc.recalculate(ref) == ref
    changed = json.loads(json.dumps(ref))
    changed["minimal_cover"] = []
    assert recalc.recalculate(changed) != changed
    changed = json.loads(json.dumps(ref))
    changed["expected_foreign_keys"][0]["source_columns"] = ["wrong_attribute"]
    with pytest.raises(ValueError, match="FK"):
        recalc.recalculate(changed)


def test_campaign_records_pending_post_generation_metric_without_model_call(monkeypatch):
    campaign = module("campaign_v2")
    refs_dir = ROOT / "runs/revision-v2/referencias-candidatas-semanticas-v4"
    selection = ROOT / "runs/revision-v2/rschema-candidatos-v2/manifest.json"
    plan = campaign.make_candidate(None, selection)
    slot = plan["slots"][0]
    ref = json.loads((refs_dir / f"{slot['case']}.json").read_text())
    plan["reference_sha256"] = {slot["case"]: "test-double"}
    monkeypatch.setattr(campaign, "validate_ready", lambda *args: {slot["case"]: ref})
    monkeypatch.setattr(campaign, "load", lambda *args: {slot["case"]: {"question": ref["question"]}})
    calls = []

    monkeypatch.setattr(campaign, "check_monitor_preflight", lambda: {"status": "test_double"})

    def fake_run(current, output, *, requirements, expected, monitor_policy):
        assert monitor_policy == campaign.MONITOR_POLICY
        assert requirements == ref["question"] and expected is ref
        if (output / f"{current['id']}.json").exists():
            return "existing"
        calls.append(current["id"])
        (output / f"{current['id']}.json").write_text(json.dumps({
            "slot": current, "status": "recorded", "run": {"status": "error", "trace": []}}))
        return "recorded"

    monkeypatch.setattr(campaign, "run_slot", fake_run)
    output = ROOT / "runs/revision-v2" / f"phase061-campaign-test-{uuid4().hex}"
    try:
        assert campaign.execute(plan, output, Path("unused"), refs_dir, Path("unused"), selected_id=slot["id"])
        derived = json.loads((output / f"{slot['id']}-semantic.json").read_text())
        assert derived["semantic_metrics"]["status"] == "prediction_absent"
        assert derived["formal_acceptance"] is False and derived["reference_approval_status"].startswith("draft_")
        assert calls == [slot["id"]]
        assert campaign.execute(plan, output, Path("unused"), refs_dir, Path("unused"), selected_id=slot["id"])
        assert calls == [slot["id"]]
    finally:
        shutil.rmtree(output, ignore_errors=True)
