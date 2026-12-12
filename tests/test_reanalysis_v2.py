import csv
import json
from pathlib import Path

import pytest

from modelador.evaluation_v2 import recover_proposal


def _module():
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "scripts/revision_v2/reanalyze.py"
    spec = importlib.util.spec_from_file_location("reanalyze_v2", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_v1_integrity_and_safe_output():
    module = _module()
    root = Path(__file__).resolve().parents[1]
    rows, manifest, info = module.verify_v1(root)
    assert len(rows) == 68 and len(manifest) == 408
    assert info["integral_by_repetition_v1"] == {"1": 32, "2": 11}
    with pytest.raises(ValueError):
        module.safe_output(root, root / "runs/benchmark-definitivo/repeticion-1")
    with pytest.raises(ValueError):
        module.safe_output(root, root / "paper/data")


def test_reanalysis_real_archive(tmp_path):
    module = _module()
    root = Path(__file__).resolve().parents[1]
    # La salida de la prueba permanece bajo el único árbol V2 autorizado.
    output = root / "runs/revision-v2/test-reanalysis-v2"
    summary = module.reanalyze(root, output)
    assert summary["recoverable_fds"] == 51
    assert summary["no_final_json"] == 17
    assert summary["quality_r1_cells"] == 24
    assert summary["quality_r1_integral_success"] == 16
    assert summary["r2_concordant"] == 20
    assert summary["qwen9b_pedidos_single"]["evaluation"]["equivalent"] is False
    assert len(list(csv.DictReader((output / "resultados_por_ejecucion.csv").open()))) == 68
    hashes = json.loads((output / "sha256_salida.json").read_text())["files"]
    assert all(module.sha(output / name) == value for name, value in hashes.items())


def test_rejected_trace_recovery_does_not_claim_acceptance():
    proposal = recover_proposal({"mode": "single", "status": "error", "trace": [
        {"agent": "single", "output": {"attributes": ["a"], "functional_dependencies": [], "tables": []}}
    ]})
    assert proposal["status"] == "rejected_trace"
    assert proposal["analysis"]["attributes"] == ["a"]
    assert recover_proposal({"mode": "multi", "status": "error", "trace": []})["status"] == "absent"
