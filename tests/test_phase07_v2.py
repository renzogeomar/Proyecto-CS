"""Puertas V2 de referencias, protocolo y alineación; ninguna inferencia real."""

import hashlib
import json
import shutil
import sys
from collections import Counter
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/revision_v2"))

import blind_alignment_packet_v2 as blind  # noqa: E402
import campaign_v2 as campaign  # noqa: E402
import evaluate_external_v2 as external  # noqa: E402
import export_campaign_v2 as exporter  # noqa: E402
import freeze_references_v2 as freezer  # noqa: E402
import prepare_references_phase07 as prepare  # noqa: E402
from recalculate_reference_v2 import recalculate  # noqa: E402

SOURCE = Path("/tmp/rschema-v2-locked/annotation.jsonl")
SELECTION = ROOT / "runs/revision-v2/rschema-candidatos-v2/manifest.json"
REVIEWED = ROOT / "runs/revision-v2/referencias-revisadas-fase07-v1"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_six_reviews_match_original_and_remain_unfrozen():
    if not SOURCE.exists():
        pytest.skip("JSONL original privado no disponible en este entorno")
    assert sha(SOURCE) == "3ab18c248076f2df7ed4f82b3f8e4dc670b6973a1ce5d65caf3930aed9b7c4e4"
    manifest = json.loads((REVIEWED / "manifest.json").read_text())
    decisions = json.loads((REVIEWED / "decisiones-investigador.json").read_text())
    selected = json.loads(SELECTION.read_text())["selection"]["six"]
    assert len(set(selected)) == len(manifest["rows"]) == 6
    assert manifest["selection_manifest_sha256"] == sha(SELECTION)
    assert manifest["decisions_sha256"] == sha(REVIEWED / "decisiones-investigador.json")
    assert decisions["methodology_without_specialists_approved"] is True
    assert decisions["protocol_approved"] is False and decisions["campaign_execution_authorized"] is False
    assert set(decisions["cases"]) == set(selected)
    for case in selected:
        ref = json.loads((REVIEWED / f"{case}.json").read_text())
        assert ref["researcher_decisions"]["approval"] is True
        assert ref["adjudication_status"] == "draft_pending_researcher_review"
        assert recalculate(ref) == ref
        assert decisions["cases"][case]["candidate_sha256"] == sha(REVIEWED / f"{case}.json")
    assert not any(REVIEWED.glob("approval-to-execute*.json"))


def test_source_and_selection_tampering_rejected(tmp_path):
    if not SOURCE.exists():
        pytest.skip("JSONL original privado no disponible en este entorno")
    candidates = ROOT / "runs/revision-v2/referencias-candidatas-semanticas-v4"
    altered = tmp_path / "annotation.jsonl"
    altered.write_bytes(SOURCE.read_bytes() + b"\n")
    output = ROOT / "runs/revision-v2" / f"phase07-test-{uuid4().hex}"
    with pytest.raises(ValueError, match="Hash RSchema"):
        prepare.prepare(candidates, altered, SELECTION, output)
    assert not output.exists()
    changed_selection = tmp_path / "manifest.json"
    manifest = json.loads(SELECTION.read_text())
    manifest["upstream_commit"] = "modified"
    changed_selection.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="Procedencia"):
        prepare.prepare(candidates, SOURCE, changed_selection, output)
    assert not output.exists()


def test_modified_candidate_and_stale_math_rejected(tmp_path):
    if not SOURCE.exists():
        pytest.skip("JSONL original privado no disponible en este entorno")
    candidates = ROOT / "runs/revision-v2/referencias-candidatas-semanticas-v4"
    copies = tmp_path / "candidates"
    shutil.copytree(candidates, copies)
    case = json.loads(SELECTION.read_text())["selection"]["six"][0]
    path = copies / f"{case}.json"
    ref = json.loads(path.read_text())
    ref["question"] += " altered"
    path.write_text(json.dumps(ref))
    output = ROOT / "runs/revision-v2" / f"phase07-test-{uuid4().hex}"
    with pytest.raises(ValueError, match="modificado"):
        prepare.prepare(copies, SOURCE, SELECTION, output)
    ref = json.loads((candidates / f"{case}.json").read_text())
    ref["minimal_cover"] = []
    assert recalculate(ref) != ref
    ref["expected_foreign_keys"] = []
    with pytest.raises(ValueError, match="FK"):
        recalculate(ref)


def test_freeze_rejects_criteria_approval_without_protocol_approval():
    decisions = REVIEWED / "decisiones-investigador.json"
    target = ROOT / "runs/revision-v2" / f"freeze-test-{uuid4().hex}"
    with pytest.raises(ValueError, match="Protocolo definitivo"):
        freezer.freeze(REVIEWED, decisions, SOURCE, SELECTION, target)
    assert not target.exists()


def test_mock_protocol_approval_freezes_provenance_without_execution_authorization(tmp_path):
    if not SOURCE.exists():
        pytest.skip("JSONL original privado no disponible en este entorno")
    decisions = json.loads((REVIEWED / "decisiones-investigador.json").read_text())
    decisions.update({"protocol_approved": True, "protocol_rationale": "doble de prueba, no decisión humana",
                      "protocol_approval_source": "test_double_only"})
    decision_path = tmp_path / "mock-decisions.json"
    decision_path.write_text(json.dumps(decisions))
    output = ROOT / "runs/revision-v2" / f"freeze-test-{uuid4().hex}"
    try:
        value = freezer.freeze(REVIEWED, decision_path, SOURCE, SELECTION, output)
        assert value["status"] == "frozen_not_executed"
        plan = json.loads((output / "plan.json").read_text())
        provenance = json.loads((output / "provenance.json").read_text())
        assert plan["protocol_sha256"] == provenance["protocol_sha256"]
        assert len(plan["reference_sha256"]) == 6
        assert not (output / "autorizacion-ejecucion.json").exists()
    finally:
        shutil.rmtree(output, ignore_errors=True)


def test_freeze_rejects_changed_selection_and_reference_content(tmp_path):
    if not SOURCE.exists():
        pytest.skip("JSONL original privado no disponible en este entorno")
    decisions = json.loads((REVIEWED / "decisiones-investigador.json").read_text())
    decisions.update({"protocol_approved": True, "protocol_rationale": "doble de prueba",
                      "protocol_approval_source": "test_double_only"})
    decision_path = tmp_path / "mock-decisions.json"
    decision_path.write_text(json.dumps(decisions))
    altered_selection = tmp_path / "selection.json"
    altered_selection.write_text(SELECTION.read_text() + " ")
    output = ROOT / "runs/revision-v2" / f"freeze-test-{uuid4().hex}"
    with pytest.raises(ValueError, match="Manifiesto de selección"):
        freezer.freeze(REVIEWED, decision_path, SOURCE, altered_selection, output)
    copies = tmp_path / "references"
    shutil.copytree(REVIEWED, copies)
    case = json.loads(SELECTION.read_text())["selection"]["six"][0]
    candidate = copies / f"{case}.json"
    changed = json.loads(candidate.read_text())
    changed["question"] += " alterado"
    candidate.write_text(json.dumps(changed))
    decisions["cases"][case]["candidate_sha256"] = sha(candidate)
    decision_path.write_text(json.dumps(decisions))
    with pytest.raises(ValueError, match="Requisito privado"):
        freezer.freeze(copies, decision_path, SOURCE, SELECTION, output)
    assert not output.exists()


def _ready_fixture(tmp_path, monkeypatch):
    plan = campaign.make_candidate(SOURCE, SELECTION)
    plan.update({"status": "ready_after_human_approval", "reference_status": "researcher_reviewed",
                 "options_status": "pilot_verified"})
    refs = tmp_path / "references"
    refs.mkdir()
    for case in json.loads(SELECTION.read_text())["selection"]["six"]:
        item = json.loads((REVIEWED / f"{case}.json").read_text())
        item["adjudication_status"] = "approved_by_researcher"  # doble de prueba, nunca se conserva
        (refs / f"{case}.json").write_text(json.dumps(item))
    plan["reference_sha256"] = {p.stem: sha(p) for p in refs.glob("*.json")}
    monkeypatch.setattr(campaign, "local_json", lambda path: {"models": [
        {"name": model, "digest": digest} for model, _, digest in campaign.MODELS.values()]})
    approval = tmp_path / "approval.json"

    def authorize():
        approval.write_text(json.dumps({"authorized": True, "plan_sha256": hashlib.sha256(
            json.dumps(plan, sort_keys=True).encode()).hexdigest()}))

    authorize()
    return plan, refs, approval, authorize


def test_ready_gate_rejects_code_options_reference_and_missing_execution_approval(tmp_path, monkeypatch):
    if not SOURCE.exists():
        pytest.skip("JSONL original privado no disponible en este entorno")
    plan, refs, approval, authorize = _ready_fixture(tmp_path, monkeypatch)
    assert len(campaign.validate_ready(plan, approval, SOURCE, refs)) == 6
    plan["code_sha256"]["src/modelador/evaluation_v2.py"] = "0" * 64
    authorize()
    with pytest.raises(ValueError, match="Código"):
        campaign.validate_ready(plan, approval, SOURCE, refs)
    plan["code_sha256"] = campaign.code_hashes()
    plan["selection_manifest_sha256"] = "0" * 64
    authorize()
    with pytest.raises(ValueError, match="Selección"):
        campaign.validate_ready(plan, approval, SOURCE, refs)
    plan["selection_manifest_sha256"] = sha(SELECTION)
    plan["protocol_sha256"] = "0" * 64
    authorize()
    with pytest.raises(ValueError, match="Protocolo"):
        campaign.validate_ready(plan, approval, SOURCE, refs)
    plan["protocol_sha256"] = sha(campaign.PROTOCOL)
    plan["slots"][0]["options"]["temperature"] = 0.9
    authorize()
    with pytest.raises(ValueError, match="Puestos o parámetros"):
        campaign.validate_ready(plan, approval, SOURCE, refs)
    plan["slots"][0]["options"]["temperature"] = 0.2
    authorize()
    target = next(refs.glob("*.json"))
    target.write_text(target.read_text() + " ")
    with pytest.raises(ValueError, match="alterada"):
        campaign.validate_ready(plan, approval, SOURCE, refs)
    target.write_text(target.read_text().rstrip())
    plan["reference_sha256"][target.stem] = sha(target)
    authorize()
    approval.write_text(json.dumps({"authorized": False, "plan_sha256": "invalid"}))
    with pytest.raises(ValueError, match="Autorización"):
        campaign.validate_ready(plan, approval, SOURCE, refs)


def test_plan_balance_queries_and_no_reference_text():
    if not SOURCE.exists():
        pytest.skip("JSONL original privado no disponible en este entorno")
    plan = campaign.make_candidate(SOURCE, SELECTION)
    slots = plan["slots"]
    assert len(slots) == len({x["id"] for x in slots}) == 144
    for field, count in (("case", 24), ("configuration", 36), ("mode", 72), ("seed", 48)):
        assert set(Counter(x[field] for x in slots).values()) == {count}
    assert sum(1 if x["mode"] == "single" else 3 for x in slots) == 288
    assert all(x["design_timeout_seconds"] == x["options"]["timeout_seconds"] == 1800 for x in slots)
    assert all(x["allow_resident_transition"] and x["options"]["json_retries"] == 0 for x in slots)
    assert "question" not in json.dumps(plan) and "published_schema" not in json.dumps(plan)


def test_blind_packet_and_alignment_hash_gate(tmp_path):
    case = json.loads(SELECTION.read_text())["selection"]["six"][0]
    ref_path = REVIEWED / f"{case}.json"
    ref = json.loads(ref_path.read_text())
    record = tmp_path / "record.json"
    record.write_text(json.dumps({"slot": {"case": case, "id": "hidden-model-mode-seed",
        "input_sha256": ref["question_sha256"], "model": "secret-model", "mode": "multi", "seed": 42},
        "run": {"status": "error", "trace": []}}))
    packet = blind.packet(record, ref_path)
    assert not any(key in packet for key in ("model", "mode", "seed", "seconds", "formal_acceptance", "slot"))
    assert packet["run_sha256"] == sha(record) and packet["reference_sha256"] == sha(ref_path)
    packet.update({"reviewer": "Investigador", "rationale": "Alineación pendiente documentada"})
    alignment_path = tmp_path / "alignment.json"
    alignment_path.write_text(json.dumps(packet))
    result = external.evaluate(record, ref_path, alignment_path)
    assert result["semantic_metrics"]["status"] == "prediction_absent"
    packet["reference_sha256"] = "0" * 64
    alignment_path.write_text(json.dumps(packet))
    with pytest.raises(ValueError, match="hashes"):
        external.evaluate(record, ref_path, alignment_path)


def test_export_preserves_attempts_without_selecting_best():
    root = ROOT / "runs/revision-v2" / f"export-test-{uuid4().hex}"
    inputs = root / "records"
    output = root / "derived"
    inputs.mkdir(parents=True)
    slot = {"id": "test-slot", "case": "case", "configuration": "qwen4b", "mode": "single", "seed": 11}
    plan_path = root / "plan.json"
    plan_path.write_text(json.dumps({"slots": [slot]}))
    (inputs / "test-slot.json").write_text(json.dumps({"slot": slot, "status": "recorded",
        "run": {"status": "error", "seconds": 1}, "metrics_v2": {"accepted_design": False}}))
    try:
        result = exporter.export(plan_path, [inputs], output)
        assert result["planned_slots"] == result["recorded_attempts"] == 1
        assert result["accepted_records"] == 0
        assert (output / "attempts.csv").exists()
    finally:
        shutil.rmtree(root, ignore_errors=True)
