"""Reanálisis de solo lectura del corte V1; salidas aisladas en runs/revision-v2/."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from modelador.core import closure, parse_fds
from modelador.evaluation_v2 import (
    VERSION,
    baseline,
    compiled_foreign_keys,
    evaluate_fds,
    evaluate_foreign_keys,
    recover_proposal,
    retrospective_pair,
)

HISTORICAL_COMMIT = "f6bba9deae2b36911f796329687e200912bf3325"
HISTORICAL_FILES = ("paper/data/corte_68.json", "paper/data/resultados_consolidados.csv",
                    "paper/evidencias/sha256_archivos.json")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _inside(path, root):
    path, root = path.resolve(), root.resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Ruta fuera del repositorio: {path}")
    return path


def verify_v1(root):
    root = root.resolve()
    commit_check = subprocess.run(["git", "cat-file", "-t", HISTORICAL_COMMIT], cwd=root,
                                  capture_output=True, text=True, check=False)
    if commit_check.returncode or commit_check.stdout.strip() != "commit":
        raise ValueError("Commit histórico V1 no disponible")
    cut = json.loads((root / HISTORICAL_FILES[0]).read_text())
    manifest = json.loads((root / HISTORICAL_FILES[2]).read_text())
    rows = list(csv.DictReader((root / HISTORICAL_FILES[1]).open(newline="", encoding="utf-8")))
    if len(rows) != 68 or len({r["run_id"] for r in rows}) != 68 or len(manifest) != 408 or len(cut["states"]) != 68:
        raise ValueError("Conteo o unicidad V1 incorrectos")
    if Counter(r["repetition"] for r in rows) != Counter({"1": 48, "2": 20}):
        raise ValueError("Repeticiones V1 incorrectas")
    if Counter(r["integral_success"] for r in rows) != Counter({"True": 43, "False": 25}):
        raise ValueError("Éxitos V1 incorrectos")
    if {rep: sum(r["integral_success"] == "True" and r["repetition"] == rep for r in rows)
            for rep in ("1", "2")} != {"1": 32, "2": 11}:
        raise ValueError("Éxitos por repetición V1 incorrectos")
    if any(r["git_commit"] != HISTORICAL_COMMIT for r in rows):
        raise ValueError("Commit V1 inesperado")
    for relative, expected in manifest.items():
        path = _inside(root / relative, root)
        if not path.is_file() or sha(path) != expected:
            raise ValueError(f"Evidencia V1 ausente o alterada: {relative}")
    for relative, expected in cut["states"].items():
        if manifest.get(relative) != expected:
            raise ValueError(f"Estado fuera del manifiesto: {relative}")
    for row in rows:
        relative = row["evidence"]
        if relative not in manifest:
            raise ValueError(f"Evidencia no congelada: {relative}")
        state = str(Path(relative).parents[2] / "estado.json")
        if state not in cut["states"]:
            raise ValueError(f"Estado no congelado: {state}")
    return rows, manifest, {"runs": len(rows), "states": len(cut["states"]), "files": len(manifest),
                            "repetitions": {"1": 48, "2": 20}, "integral_success_v1": 43,
                            "integral_by_repetition_v1": {"1": 32, "2": 11},
                            "historical_commit": HISTORICAL_COMMIT}


def safe_output(root, output):
    allowed = (root / "runs/revision-v2").resolve()
    output = output.resolve()
    if not output.is_relative_to(allowed) or output == allowed:
        raise ValueError("La salida debe estar bajo runs/revision-v2/ y fuera de V1")
    return output


def _write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _extract(run):
    return recover_proposal(run)


def reanalyze(root, output):
    root = root.resolve()
    output = safe_output(root, output)
    rows, manifest, integrity = verify_v1(root)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
                          text=True, check=True).stdout.strip()
    cases = {case["id"]: case["expected"] for case in json.loads((root / "experiments/cases/reference.json").read_text())}
    baselines = {case: baseline(expected) for case, expected in cases.items()}
    result_rows, fd_rows, fk_rows, ablation_rows = [], [], [], []
    artifacts = {}
    for row in rows:
        relative = row["evidence"]
        evidence = json.loads((root / relative).read_text())
        run = evidence["run"]
        if run.get("status") != row["status"]:
            raise ValueError(f"Estado inconsistente: {relative}")
        proposal = _extract(run)
        analysis = proposal["analysis"]
        expected = cases[row["case"]]
        fds = evaluate_fds(expected["functional_dependencies"],
                           analysis.get("functional_dependencies") if analysis else None,
                           expected["attributes"],
                           predicted_universe=analysis.get("attributes") if analysis else None)
        artifact = run.get("artifact") or {}
        predicted_fks = artifact.get("foreign_keys") if run.get("status") == "ok" else None
        tables = proposal["tables"] if run.get("status") == "ok" else None
        fks = evaluate_foreign_keys(expected.get("expected_foreign_keys"), predicted_fks, tables,
                                    compiled=compiled_foreign_keys(artifact.get("ddl")))
        pair = retrospective_pair(proposal) if row["mode"] == "single" else {"status": "not_single"}
        options = json.loads(row["options_json"] or "{}")
        base = {"run_id": row["run_id"], "repetition": row["repetition"], "configuration": row["configuration"],
                "profile": row["profile"], "case": row["case"], "mode": row["mode"],
                "load_state": row["load_state"], "seed": options.get("seed"), "status": row["status"],
                "integral_success_v1": row["integral_success"], "fd_precision_v1": row["fd_precision"],
                "fd_recall_v1": row["fd_recall"], "evidence": relative, "evidence_sha256": manifest[relative],
                "historical_commit": row["git_commit"], "evaluator_version": VERSION}
        result_rows.append({**base, "fd_status_v2": fds["status"],
                            "fd_literal_precision_v2": fds.get("literal_precision"),
                            "fd_literal_recall_v2": fds.get("literal_recall"),
                            "fd_entailment_precision_v2": fds.get("entailment_precision"),
                            "fd_entailment_recall_v2": fds.get("entailment_recall"),
                            "fd_equivalent_v2": fds.get("equivalent"), "fk_status_v2": fks["status"],
                            "fk_precision_v2": fks.get("precision"), "fk_recall_v2": fks.get("recall"),
                            "fk_f1_v2": fks.get("f1"), "fk_exact_v2": fks.get("exact"),
                            "proposal_status": proposal["status"]})
        fd_rows.append({**base, "fd_status_v2": fds["status"], "reference_rules": _json(fds.get("reference_rules")),
                        "predicted_rules": _json(fds.get("predicted_rules")),
                        "predicted_implied": _json(fds.get("predicted_implied")),
                        "predicted_not_implied": _json(fds.get("predicted_not_implied")),
                        "reference_implied": _json(fds.get("reference_implied")),
                        "reference_not_implied": _json(fds.get("reference_not_implied")),
                        "fd_equivalent_v2": fds.get("equivalent")})
        fk_rows.append({**base, "fk_status_v2": fks["status"], "fk_reason": fks.get("reason"),
                        "tp": fks.get("tp"), "fp": fks.get("fp"), "fn": fks.get("fn"),
                        "precision": fks.get("precision"), "recall": fks.get("recall"),
                        "f1": fks.get("f1"), "exact": fks.get("exact"),
                        "expected": _json(fks.get("expected")), "predicted": _json(fks.get("predicted")),
                        "missing": _json(fks.get("missing")), "extra": _json(fks.get("extra")),
                        "compiled_status": fks.get("compiled_status"),
                        "compiled_matches_predicted": fks.get("compiled_matches_predicted")})
        if row["mode"] == "single":
            ablation_rows.append({**base, "pair_status": pair["status"], "input_sha256": pair.get("input_sha256"),
                                  "original": _json(pair.get("original")), "synthesis": _json(pair.get("synthesis")),
                                  "reason": pair.get("reason"),
                                  "fd_equivalent_v2": fds.get("equivalent")})
        artifacts[row["run_id"]] = {"analysis": artifact.get("analysis"), "tables": artifact.get("tables"),
                                    "status": run["status"], "integral": row["integral_success"],
                                    "configuration": row["configuration"], "case": row["case"],
                                    "mode": row["mode"], "load": row["load_state"],
                                    "repetition": row["repetition"], "seed": options.get("seed")}
    groups = defaultdict(list)
    for item in result_rows:
        if item["repetition"] == "1":
            key = (item["configuration"], item["profile"], item["case"], item["mode"], item["seed"])
            groups[key].append(item)
    quality = []
    for key, members in sorted(groups.items(), key=lambda x: str(x[0])):
        members = sorted(members, key=lambda x: x["load_state"])
        if {x["load_state"] for x in members} != {"cold", "warm"}:
            raise ValueError(f"Pareja cold/warm incompleta: {key}")
        a, b = (artifacts[x["run_id"]] for x in members)
        concordant = all(a[field] == b[field] for field in ("status", "integral", "analysis", "tables"))
        quality.append({"configuration": key[0], "profile": key[1], "case": key[2], "mode": key[3],
                        "seed": key[4], "quality_status": "concordant" if concordant else "discordant",
                        "integral_success_v1": a["integral"] if concordant else "",
                        "cold_run_id": next(x["run_id"] for x in members if x["load_state"] == "cold"),
                        "warm_run_id": next(x["run_id"] for x in members if x["load_state"] == "warm"),
                        "cold_evidence": next(x["evidence"] for x in members if x["load_state"] == "cold"),
                        "warm_evidence": next(x["evidence"] for x in members if x["load_state"] == "warm")})
    lookup = {(x["configuration"], x["profile"], x["case"], x["mode"], x["load_state"], x["seed"]): x for x in result_rows if x["repetition"] == "1"}
    r2_checks = []
    for item in (x for x in result_rows if x["repetition"] == "2"):
        key = (item["configuration"], item["profile"], item["case"], item["mode"], item["load_state"], item["seed"])
        original = lookup.get(key)
        if original is None:
            r2_checks.append(False)
            continue
        a, b = artifacts[original["run_id"]], artifacts[item["run_id"]]
        r2_checks.append(all(a[field] == b[field] for field in ("status", "integral", "analysis", "tables")))
    qwen = next((x for x in rows if x["repetition"] == "1" and x["configuration"] == "qwen9b"
                 and x["case"] == "pedidos_tienda" and x["mode"] == "single" and x["load_state"] == "cold"), None)
    qwen_case = None
    if qwen:
        evidence = json.loads((root / qwen["evidence"]).read_text())
        proposal = recover_proposal(evidence["run"])
        if proposal["analysis"]:
            expected = cases["pedidos_tienda"]
            ref_rules = parse_fds(expected["functional_dependencies"], expected["attributes"])
            got_rules = parse_fds(proposal["analysis"]["functional_dependencies"], expected["attributes"])
            qwen_case = {"run_id": qwen["run_id"], "reference_rules": expected["functional_dependencies"],
                         "inferred_rules": proposal["analysis"]["functional_dependencies"],
                         "closures": [{"determinant": sorted(left), "reference": sorted(closure(left, ref_rules)),
                                       "inferred": sorted(closure(left, got_rules))}
                                      for left in sorted({x[0] for x in ref_rules + got_rules}, key=lambda x: sorted(x))],
                         "evaluation": evaluate_fds(expected["functional_dependencies"], proposal["analysis"]["functional_dependencies"], expected["attributes"])}
    summary = {"evaluator_version": VERSION, "generated_utc": datetime.now(timezone.utc).isoformat(),
               "v1_integrity": integrity, "analysis_head_commit": head,
               "head_is_historical_commit": head == HISTORICAL_COMMIT,
               "recoverable_fds": sum(x["fd_status_v2"] == "evaluable" for x in result_rows),
               "no_final_json": sum(x["proposal_status"] == "absent" for x in result_rows),
               "compiled_ddl": sum(x["ddl_success"] == "True" for x in rows),
               "quality_r1_cells": len(quality), "quality_r1_concordant": sum(x["quality_status"] == "concordant" for x in quality),
               "quality_r1_integral_success": sum(x["integral_success_v1"] == "True" for x in quality),
               "quality_r1_by_configuration": {config: {"cells": sum(x["configuration"] == config for x in quality),
                       "success": sum(x["configuration"] == config and x["integral_success_v1"] == "True" for x in quality)}
                    for config in sorted({x["configuration"] for x in quality})},
               "r2_concordant": sum(r2_checks), "r2_total": len(r2_checks),
               "fd_status_counts": dict(Counter(x["fd_status_v2"] for x in result_rows)),
               "fd_equivalent": sum(x["fd_equivalent_v2"] is True for x in result_rows),
               "fd_not_equivalent": sum(x["fd_equivalent_v2"] is False for x in result_rows),
               "fk_status_counts": dict(Counter(x["fk_status_v2"] for x in result_rows)),
               "fk_exact": sum(x["fk_exact_v2"] is True for x in result_rows),
               "ablation_status_counts": dict(Counter(x["pair_status"] for x in ablation_rows)),
               "ablation_original_3nf": sum(json.loads(x["original"]).get("valid_3nf") is True for x in ablation_rows
                                              if x["pair_status"] == "evaluable"),
               "ablation_synthesis_3nf": sum(json.loads(x["synthesis"]).get("valid_3nf") is True for x in ablation_rows
                                               if x["pair_status"] == "evaluable"),
               "qwen9b_pedidos_single": qwen_case}
    output.mkdir(parents=True, exist_ok=True)
    _write_csv(output / "resultados_por_ejecucion.csv", result_rows, list(result_rows[0]))
    _write_csv(output / "calidad_r1.csv", quality, list(quality[0]))
    _write_csv(output / "df_equivalencia.csv", fd_rows, list(fd_rows[0]))
    _write_csv(output / "fk_evaluacion.csv", fk_rows, list(fk_rows[0]))
    _write_csv(output / "ablacion_retrospectiva.csv", ablation_rows, list(ablation_rows[0]))
    (output / "baseline_referencia.json").write_text(_json(baselines) + "\n", encoding="utf-8")
    (output / "resumen.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = ["# Reanálisis V2 del corte histórico", "", f"Generado: {summary['generated_utc']}",
              f"Evaluador: {VERSION}. Commit V1: {HISTORICAL_COMMIT}.", "",
              f"Integridad: {integrity['runs']} ID, {integrity['files']} hashes, 48+20 ejecuciones y {integrity['integral_success_v1']} éxitos V1.",
              f"DF recuperables: {summary['recoverable_fds']}; sin JSON final: {summary['no_final_json']}; DDL compilado según V1: {summary['compiled_ddl']}.",
              f"R1: {len(quality)} celdas de calidad, {summary['quality_r1_integral_success']} éxitos, {summary['quality_r1_concordant']} parejas concordantes. Tres casos, no 24 dominios.",
              f"R2: {summary['r2_concordant']}/{summary['r2_total']} coincidencias con el puesto de R1.", "",
              "## Calidad R1 por configuración", "",
              "| Configuración | Celdas | Éxitos integrales V1 |", "|---|---:|---:|"]
    report.extend(f"| {config} | {values['cells']} | {values['success']} |"
                  for config, values in summary["quality_r1_by_configuration"].items())
    report.extend(["", "## DF, FK y ablación", "",
              f"DF: {summary['fd_equivalent']}/{summary['recoverable_fds']} equivalentes; {summary['fd_not_equivalent']} no equivalentes.",
              f"FK: {summary['fk_exact']}/43 coincidencias exactas entre los diseños aceptados; estados: {_json(summary['fk_status_counts'])}.",
              f"Single: 24/32 parejas recuperables; 3FN local original {summary['ablation_original_3nf']}/24, síntesis {summary['ablation_synthesis_3nf']}/24.",
              "La baseline desde DF de referencia obtuvo:", ""])
    report.extend(f"- {case}: {len(value['tables'])} tablas, {len(value['derived_foreign_keys'])} FK, "
                  f"3FN={value['audit']['valid_3nf']}, chase={value['audit']['lossless_join']}; DDL no compilado sin tipos verificados."
                  for case, value in baselines.items())
    if qwen_case:
        evaluation = qwen_case["evaluation"]
        order = next(x for x in qwen_case["closures"] if x["determinant"] == ["order_id"])
        report.extend(["", "Qwen 9B, pedidos Single: equivalencia lógica "
                       f"{evaluation['equivalent']}; precisión por implicación {evaluation['entailment_precision']}, "
                       f"cobertura {evaluation['entailment_recall']}. Clausura de order_id: "
                       f"referencia {_json(order['reference'])}; inferida {_json(order['inferred'])}."])
    report.extend(["",
              "## Límites", "", "La equivalencia de DF es relativa al universo y la referencia históricos. Las tasas de implicación dependen de la cubierta de reglas.",
              "Las FK históricas se alinean por PK única; propuestas sin alineación inequívoca quedan pendientes.",
              "La síntesis retrospectiva utiliza DF ya extraídas y no constituye ablación prospectiva controlada.",
              "No se realizaron nuevas inferencias, inserciones SQL ni monitorización por PID.", "",
              f"Estados FK: {_json(summary['fk_status_counts'])}.",
              f"Estados ablación: {_json(summary['ablation_status_counts'])}."])
    (output / "informe.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    files = {p.name: sha(p) for p in sorted(output.iterdir()) if p.is_file() and p.name != "sha256_salida.json"}
    (output / "sha256_salida.json").write_text(json.dumps({"generated_utc": summary["generated_utc"], "files": files}, indent=2) + "\n", encoding="utf-8")
    verify_v1(root)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    if args.verify_only:
        print(json.dumps(verify_v1(root)[2], ensure_ascii=False))
    else:
        output = args.output or root / "runs/revision-v2/reanalisis-v1"
        print(json.dumps(reanalyze(root, output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
