"""Regresiones de fixtures, selección sectorial y piloto ya registrado."""

import csv
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def module(name):
    path = ROOT / "scripts/revision_v2" / f"{name}.py"
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


def test_new_fk_fixtures_do_not_reuse_inserted_primary_keys():
    fixtures = ROOT / "experiments/revision_v2/sql_fixtures_v2"
    for case, table, key, fk in (("pedidos_tienda", "pedidos", "order_id", "customer_id"),
                                  ("citas_clinica", "appointments", "appointment_id", "patient_id")):
        old = json.loads((ROOT / "experiments/revision_v2/sql_fixtures" / f"{case}.json").read_text())
        new = json.loads((fixtures / f"{case}.json").read_text())
        assert old[-1]["values"][key] == 1
        assert new[-1]["values"][key] == 2
        assert new[-1]["values"][fk] == 999
        assert new[-1]["expected_sqlstate"] == "23503"
        assert new[-1]["values"][key] not in {x["values"][key] for x in new[:-1]
                                                   if x["table"] == table and x.get("expected_sqlstate") is None}


def test_sector_selection_balances_sizes_and_domains():
    selector = module("select_rschema")
    rows = []
    for size in (3, 4, 5):
        for index in range(12):
            rows.append({"id": f"case-{size}-{index}", "tables": size, "sector": f"sector-{index}",
                         "domain": [f"sector-{index}"]})
    result = selector.select(rows)
    assert len(result["six"]) == 6 and len(set(result["six_sectors"])) == 6
    assert len(result["twelve"]) == 12 and len(set(result["twelve_sectors"])) == 12
    by_id = {x["id"]: x for x in rows}
    assert [by_id[x]["tables"] for x in result["six"]] == [3, 4, 5, 3, 4, 5]
    assert result["six"] == result["twelve"][:6]
    assert result == selector.select(list(reversed(rows)))


def test_real_manifest_has_six_sectors_and_private_forms():
    path = ROOT / "runs/revision-v2/rschema-candidatos-v2"
    manifest = json.loads((path / "manifest.json").read_text())
    assert manifest["eligible_count"] == 282
    assert len(set(manifest["selection"]["six_sectors"])) == 6
    assert len(set(manifest["selection"]["twelve_sectors"])) == 12
    assert all((path / "fichas_privadas" / f"{x}.md").exists() for x in manifest["selection"]["six"])


def test_pilot_recorded_is_not_generation_success():
    path = ROOT / "runs/revision-v2/piloto-real-v2"
    for budget, failure in ((1536, "ollama_output_limit"), (8192, "ollama_timeout")):
        base = f"deepseek-standard-{budget}-single"
        record = json.loads((path / f"{base}.json").read_text())
        assert record["status"] == "recorded"
        assert record["run"]["status"] == "error"
        assert record["run"]["trace"][0]["error_code"] == failure
        with (path / f"{base}-resources.csv").open() as handle:
            assert len(list(csv.DictReader(handle))) > 0


def test_timeout_amendment_keeps_context_and_is_uniform(monkeypatch):
    pilot = module("pilot_ollama")
    monkeypatch.setattr(pilot, "local_json", lambda endpoint: {"version": "test"})
    monkeypatch.setattr(pilot, "provenance", lambda: {"evaluator_version": "2.0.0"})
    plan = pilot.build_plan(digest="a" * 64, timeout_seconds=1800)
    assert {x["options"]["timeout_seconds"] for x in plan["slots"]} == {1800}
    assert {x["options"]["num_ctx"] for x in plan["slots"]} == {16384}
