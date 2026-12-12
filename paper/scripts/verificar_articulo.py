"""Verifica corte, aritmética, trazabilidad, bibliografía y compilación sin inferencias."""

import argparse
import hashlib
import importlib.util
import itertools
import json
import re
import subprocess
from collections import Counter

from analizar_resultados import CONFIGS, rows
from consolidar_resultados import PAPER, ROOT, read, read_csv


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-pdf", action="store_true")
    args = parser.parse_args()
    data = rows()
    manifest = read(PAPER / "data/corte_68.json")
    assert len(data) == len(manifest["states"]) == 68
    assert len({r["run_id"] for r in data}) == 68
    counts = Counter(int(r["repetition"]) for r in data)
    assert counts == {1: 48, 2: 20}
    primary = [r for r in data if r["repetition"] == 1]
    combinations = {
        (r["configuration"], r["case"], r["mode"], r["load_state"]) for r in primary
    }
    assert combinations == set(
        itertools.product(
            CONFIGS,
            ["matricula_universitaria", "pedidos_tienda", "citas_clinica"],
            ["single", "multi"],
            ["cold", "warm"],
        )
    )
    assert sum(r["integral_success"] for r in data) == 43
    assert sum(r["integral_success"] for r in primary) == 32
    assert not any(r["status"] == "cancelled" for r in data)
    spec = importlib.util.spec_from_file_location(
        "verify_core", ROOT / "src/modelador/core.py"
    )
    core = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(core)
    for row in data:
        stored = read(ROOT / row["evidence"])
        run = stored["run"]
        metrics = stored["metrics"]
        if run["status"] == "ok":
            a = run["artifact"]
            audit = core.audit_model(
                a["analysis"]["attributes"],
                a["analysis"]["functional_dependencies"],
                a["tables"],
            )
            assert audit == a["audit"], row["run_id"]
            assert metrics["integral_success"] == (
                metrics["schema_success"]
                and metrics["fd_precision"] == 1
                and metrics["fd_recall"] == 1
                and audit["valid_3nf"]
                and stored["postgres"]["status"] == "passed"
            )
        for key in ("cpu_percent", "ram_used_mib", "gpu_percent", "vram_used_mib"):
            assert row[key + "_n"] == row["resource_samples"] or (
                key == "cpu_percent" and row[key + "_n"] == row["resource_samples"] - 1
            )
            assert row[key + "_max"] >= row[key + "_mean"] >= 0
        assert row["cpu_after_first_n"] == row["resource_samples"] - 1
    sha = read(PAPER / "evidencias/sha256_archivos.json")
    for relative, expected in sha.items():
        assert hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == expected, (
            relative
        )
    bib = (PAPER / "references.bib").read_text()
    entries = set(re.findall(r"@\w+\{([^,]+),", bib))
    text = "\n".join(
        p.read_text()
        for p in [PAPER / "main.tex", *sorted((PAPER / "sections").glob("*.tex"))]
    )
    cited = {
        key.strip()
        for group in re.findall(r"\\cite\{([^}]+)\}", text)
        for key in group.split(",")
    }
    verified = {
        r["clave"] for r in read_csv(PAPER / "evidencias/verificacion_referencias.csv")
    }
    assert entries == cited == verified and entries, (entries - cited, cited - entries)
    pdf_pages = None
    if not args.skip_pdf:
        log = (PAPER / "output/main.log").read_text(errors="replace")
        assert not re.search(r"Overfull|undefined|LaTeX Error|Missing character", log)
        info = subprocess.check_output(
            ["pdfinfo", str(PAPER / "output/articulo_ieee.pdf")], text=True
        )
        pdf_pages = int(re.search(r"Pages:\s+(\d+)", info)[1])
        assert 6 <= pdf_pages <= 8
        txt = subprocess.check_output(
            ["pdftotext", str(PAPER / "output/articulo_ieee.pdf"), "-"], text=True
        )
        assert "Resumen" in txt and "Abstract—" not in txt
        assert re.search(r"Page size:\s+595(?:\.\d+)? x 841(?:\.\d+)? pts", info), info
        assert "??" not in txt
    # Las direcciones del repositorio y documentación son públicas. No se admiten DSN privados.
    for p in PAPER.rglob("*"):
        if not p.is_file() or p.suffix not in (
            ".json",
            ".csv",
            ".md",
            ".tex",
            ".py",
            ".bib",
            ".sql",
            ".dot",
        ):
            continue
        value = p.read_text()
        assert not re.search(
            r"sk-or-v1-[A-Za-z0-9]{15,}|postgres(?:ql)?://[^\s\"\']+:[^\s\"\']+@", value
        ), p
    report = {
        "valid_runs": 68,
        "principal": 48,
        "complementary": 20,
        "integral_success": 43,
        "evidence_files_verified": len(sha),
        "references_cited_verified": len(entries),
        "pdf_pages": pdf_pages,
        "figures_total": len(list((PAPER / "figures").glob("*.pdf"))),
        "figures_in_manuscript": len(re.findall(r"\\begin\{figure\*?\}", text)),
        "tables_in_manuscript": len(re.findall(r"\\begin\{table\*?\}", text)),
        "raw_evidence_unchanged": True,
        "formal_audits_recomputed": 43,
        "resource_samples": sum(int(r["resource_samples"]) for r in data),
    }
    (PAPER / "output/verificacion.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
