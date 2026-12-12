"""Regresión del primer puesto externo y seguridad de la campaña, sin inferencias."""

import hashlib
import json
import shutil
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest

from modelador.agents import validate_dictionary, validate_single_response
from modelador.core import audit_model, require_coverage
from modelador.evaluation_v2 import compare_external_v2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/revision_v2"))

import campaign_v2 as campaign  # noqa: E402
import complementary_pilot_v2 as complementary  # noqa: E402
import pilot_ollama as pilot  # noqa: E402

SOURCE = Path("/tmp/rschema-v2-locked/annotation.jsonl")
SELECTION = ROOT / "runs/revision-v2/rschema-candidatos-v2/manifest.json"
FROZEN = ROOT / "runs/revision-v2/referencias-congeladas-fase07-v1"
FIRST = (ROOT / "runs/revision-v2/campana-externa-real-v1/bloque-a7dc-qwen4b"
         / "67552f0a13602ec03b41a7dc-qwen4b-single-11.json")


def test_first_slot_is_rejected_for_undeclared_identifier_without_altering_evidence():
    if not FIRST.exists():
        pytest.skip("Evidencia privada del primer puesto no disponible")
    assert hashlib.sha256(FIRST.read_bytes()).hexdigest() == (
        "533a2c926ba2c30978324a46b046074853286c4c63d6ec59c5e15fcafd290620")
    record = json.loads(FIRST.read_text())
    output = record["run"]["trace"][0]["output"]
    assert "inspection_id" not in output["attributes"]
    assert any("inspection_id" in fd["determinant"] for fd in output["functional_dependencies"])
    assert any("inspection_id" in table["primary_key"] for table in output["tables"])
    assert any(column["name"] == "inspection_id" for column in output["dictionary"])
    with pytest.raises(ValueError) as error:
        validate_single_response(output)
    assert error.value.code == "attributes_outside_universe"
    assert record["status"] == "recorded" and record["run"]["status"] == "error"
    assert record["run"]["trace"][0]["status"] == "rejected"
    assert record["metrics_v2"]["accepted_design"] is False
    assert record["monitor_health"]["minimum_available_ram_mib"] is None
    assert record["monitor_health"]["maximum_swap_used_mib"] is None


def test_synthetic_declaration_is_representable_but_semantics_stay_pending():
    if not FIRST.exists():
        pytest.skip("Evidencia privada del primer puesto no disponible")
    output = json.loads(FIRST.read_text())["run"]["trace"][0]["output"]
    synthetic = json.loads(json.dumps(output))
    synthetic["attributes"].append("inspection_id")
    attributes = validate_single_response(synthetic)
    assert len(validate_dictionary({"columns": synthetic["dictionary"]}, attributes)) == len(attributes)
    audit = audit_model(attributes, synthetic["functional_dependencies"], synthetic["tables"])
    require_coverage(audit)
    assert audit["valid_3nf"] and audit["lossless_join"]
    reference_path = FROZEN / "references/67552f0a13602ec03b41a7dc.json"
    reference = json.loads(reference_path.read_text())
    proposal = {"analysis": {"attributes": attributes,
                             "functional_dependencies": synthetic["functional_dependencies"]},
                "tables": synthetic["tables"]}
    assert compare_external_v2(reference, proposal)["status"] == "pending_alignment"


def test_frozen_plan_hash_uses_canonical_json_and_code_changes_require_new_plan():
    if not (FROZEN / "plan.json").exists():
        pytest.skip("Plan privado congelado no disponible")
    path = FROZEN / "plan.json"
    plan = json.loads(path.read_text())
    canonical = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    assert canonical == "5ef1f2f9d0e4d4778585b9e1e544a36d7e0596ceebe90f47e6a40423201de481"
    assert json.loads((FROZEN / "provenance.json").read_text())["plan_sha256"] == canonical
    assert json.loads((FROZEN / "autorizacion-ejecucion.json").read_text())["plan_sha256"] == canonical
    assert plan["code_sha256"] != campaign.code_hashes()
    with pytest.raises(ValueError, match="Política de seguridad"):
        campaign.validate_ready(plan, FROZEN / "autorizacion-ejecucion.json", SOURCE, FROZEN / "references")


def _campaign_fixture(monkeypatch):
    if not SOURCE.exists():
        pytest.skip("RSchema privado no disponible")
    plan = campaign.make_candidate(SOURCE, SELECTION)
    slot = plan["slots"][0]
    plan["reference_sha256"] = {slot["case"]: "test-double-reference-hash"}
    monkeypatch.setattr(campaign, "validate_ready", lambda *args: {slot["case"]: {}})
    monkeypatch.setattr(campaign, "baseline", lambda *args: {"status": "test_double"})
    return plan, slot


def test_campaign_passes_pilot_policy_and_records_preflight(monkeypatch):
    plan, slot = _campaign_fixture(monkeypatch)
    assert campaign.MONITOR_POLICY == complementary.POLICY
    assert plan["monitor_policy"] == complementary.POLICY
    preflight = {"memory_before_setup": {"available_ram_mib": 3300, "swap_used_mib": 897},
                 "global_resources_before_setup": {"vram_used_global_mib": 47,
                                                   "gpu_utilization_global_percent": 0},
                 "monitor_policy": campaign.MONITOR_POLICY}
    monkeypatch.setattr(campaign, "check_monitor_preflight", lambda: preflight)
    seen = []

    def fake_runner(current, output, **kwargs):
        seen.append((current["id"], kwargs["monitor_policy"], kwargs["requirements"]))
        return "deferred_test_double"

    monkeypatch.setattr(campaign, "run_slot", fake_runner)
    output = ROOT / "runs/revision-v2" / f"phase081-test-{uuid4().hex}"
    try:
        campaign.execute(plan, output, SOURCE, FROZEN / "references", FROZEN / "autorizacion-ejecucion.json",
                         selected_id=slot["id"])
        assert seen == [(slot["id"], complementary.POLICY,
                         campaign.load(SOURCE)[slot["case"]]["question"])]
        assert json.loads((output / f"{slot['id']}-monitor-preflight.json").read_text())["memory_before_setup"][
            "swap_used_mib"] == 897
    finally:
        shutil.rmtree(output, ignore_errors=True)


def test_campaign_low_ram_preflight_records_incidence_without_runner(monkeypatch):
    plan, slot = _campaign_fixture(monkeypatch)
    monkeypatch.setattr(campaign, "_memory_pressure", lambda: {"available_ram_mib": 512, "swap_used_mib": 900})
    monkeypatch.setattr(campaign, "global_resources", lambda: {"vram_used_global_mib": 50,
                                                              "gpu_utilization_global_percent": 0})
    monkeypatch.setattr(campaign, "run_slot", lambda *args, **kwargs: pytest.fail("No se debe inferir"))
    output = ROOT / "runs/revision-v2" / f"phase081-test-{uuid4().hex}"
    try:
        with pytest.raises(ValueError, match="RAM disponible insuficiente"):
            campaign.execute(plan, output, SOURCE, FROZEN / "references",
                             FROZEN / "autorizacion-ejecucion.json", selected_id=slot["id"])
        incidents = list(output.glob(f"{slot['id']}-preflight-incidence-*.json"))
        assert len(incidents) == 1
        assert json.loads(incidents[0].read_text())["stage"] == "monitor_preflight"
        assert not (output / f"{slot['id']}.json").exists()
    finally:
        shutil.rmtree(output, ignore_errors=True)


def test_monitor_coverage_loss_cancels_before_design(monkeypatch, tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import measure_ollama

    slot = complementary.make_plan()["slots"][0]
    monkeypatch.setattr(pilot, "ollama_pid", lambda: 123)
    monkeypatch.setattr(pilot, "sample", lambda *args: ([], {}, {"processes": 0}))
    monkeypatch.setattr(pilot, "_memory_pressure", lambda: {"available_ram_mib": 5000,
                                                            "swap_used_mib": 0})
    monkeypatch.setattr(measure_ollama, "prepare_model", lambda client, thermal, metadata: metadata.update({
        "warmup": {"done": True}, "residents_before_benchmark": [{
            "digest": slot["model_digest"], "context_length": 16384}]}))
    monkeypatch.setattr(measure_ollama, "request_json", lambda client, path: {"models": [{
        "digest": slot["model_digest"], "context_length": 16384}]})
    pilot.run_slot(slot, tmp_path, provider=lambda *args: pytest.fail("No se debe inferir"),
                   monitor_policy=campaign.MONITOR_POLICY)
    record = json.loads((tmp_path / f"{slot['id']}.json").read_text())
    assert record["status"] == "incidence" and record["cancellation_origin"] == "monitor"
    assert record["error"] == "monitor_coverage_lost"
    assert (tmp_path / f"{slot['id']}-monitor-health.json").exists()


def test_monitor_cancellation_during_design_is_classified(monkeypatch, tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import measure_ollama

    slot = complementary.make_plan()["slots"][0]
    monkeypatch.setattr(pilot, "ollama_pid", lambda: 123)
    monkeypatch.setattr(pilot, "sample", lambda *args: ([{
        "pid": 123, "rss_mib": 100, "ram_used_global_mib": 1000,
        "vram_used_global_mib": 500, "gpu_utilization_global_percent": 20}], {}, {"processes": 1}))
    readings = iter((5000, 5000, 512, 512))
    monkeypatch.setattr(pilot, "_memory_pressure", lambda: {"available_ram_mib": next(readings, 512),
                                                            "swap_used_mib": 0})
    monkeypatch.setattr(measure_ollama, "prepare_model", lambda client, thermal, metadata: metadata.update({
        "warmup": {"done": True}, "residents_before_benchmark": [{
            "digest": slot["model_digest"], "context_length": 16384}]}))
    monkeypatch.setattr(measure_ollama, "request_json", lambda client, path: {"models": [{
        "digest": slot["model_digest"], "context_length": 16384}]})
    pilot.run_slot(slot, tmp_path, provider=lambda *args: (time.sleep(0.7), {"status": "cancelled",
                           "trace": []})[1], monitor_policy=campaign.MONITOR_POLICY)
    record = json.loads((tmp_path / f"{slot['id']}.json").read_text())
    assert record["status"] == "incidence" and record["cancellation_origin"] == "monitor"
    assert record["run"]["cancellation_reason"] == "ram_available_below_threshold"
    assert record["monitor_health"]["minimum_available_ram_mib"] == 512
