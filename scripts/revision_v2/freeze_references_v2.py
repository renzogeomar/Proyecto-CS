"""Congela referencias revisadas personalmente; nunca simula especialistas."""

import argparse
import hashlib
import json
from pathlib import Path

from campaign_v2 import PROTOCOL, make_candidate
from pilot_ollama import ROOT, atomic_json
from recalculate_reference_v2 import recalculate
from select_rschema import load

SELECTION_SHA256 = "27abb106bf85dc320e7f68929f7ce1b700e5d8e80d3b7999794fff52fbb19b8d"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze(candidates, decisions, schemas_path, selection_path, output):
    output = output.resolve()
    if output.exists() or not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        raise ValueError("Destino nuevo y privado bajo runs/revision-v2 obligatorio")
    decision = json.loads(decisions.read_text())
    researcher = decision.get("researcher")
    if not isinstance(researcher, str) or len(researcher.strip()) < 3:
        raise ValueError("Identificación del investigador ausente")
    if sha(selection_path) != SELECTION_SHA256:
        raise ValueError("Manifiesto de selección distinto del corte fijado")
    selected = json.loads(selection_path.read_text())["selection"]["six"]
    choices = decision.get("cases") or {}
    if set(choices) != set(selected):
        raise ValueError("Se requiere decisión individual sobre los seis casos")
    if (decision.get("methodology_without_specialists_approved") is not True or
            decision.get("approval_scope") != "six_case_criteria_and_ai_assisted_methodology_only" or
            not decision.get("approval_source") or decision.get("campaign_execution_authorized") is not False):
        raise ValueError("Procedencia o alcance de la aprobación de referencias incompleto")
    if (decision.get("protocol_approved") is not True or not decision.get("protocol_rationale") or
            not decision.get("protocol_approval_source")):
        raise ValueError("Protocolo definitivo sin aprobación motivada")
    if not PROTOCOL.exists() or decision.get("protocol_sha256") != sha(PROTOCOL):
        raise ValueError("Hash del protocolo definitivo ausente o modificado")
    originals = load(schemas_path)
    refs = {}
    for case in selected:
        source = candidates / f"{case}.json"
        item = choices[case]
        if item.get("approved") is not True or item.get("candidate_sha256") != sha(source) or not item.get("rationale"):
            raise ValueError(f"Caso {case} sin aprobación explícita o hash vigente")
        ref = json.loads(source.read_text())
        if ref.get("reference_level") != "semantic_v2" or ref.get("adjudication_status") != "draft_pending_researcher_review":
            raise ValueError("La entrada no es un borrador verificable")
        if recalculate(ref) != ref:
            raise ValueError(f"Métricas matemáticas de {case} desactualizadas; recalcula en copia nueva")
        if (ref.get("question") != originals[case]["question"] or
                hashlib.sha256(originals[case]["question"].encode()).hexdigest() != ref["question_sha256"]):
            raise ValueError("Requisito privado distinto del JSONL original")
        published = hashlib.sha256(json.dumps(originals[case]["answer"], sort_keys=True,
                                              ensure_ascii=False).encode()).hexdigest()
        if ref.get("published_schema") != originals[case]["answer"] or published != ref["published_schema_sha256"]:
            raise ValueError("Esquema publicado distinto del JSONL original")
        review = ref["researcher_decisions"]
        if review.get("approval") is not True or any(review.get(key) is None for key in
                 ("textual_fds", "schema_pk_as_domain_rule", "role_aliases", "ambiguities", "alternatives")):
            raise ValueError(f"El caso {case} aún tiene decisiones pendientes en la ficha")
        ref["adjudication_status"] = "approved_by_researcher"
        ref["approval"] = {"researcher": researcher, "rationale": item["rationale"],
                           "candidate_sha256": sha(source), "no_specialist_review": True}
        refs[case] = ref
    plan = make_candidate(schemas_path, selection_path)
    if plan["protocol_sha256"] != decision["protocol_sha256"]:
        raise ValueError("Protocolo candidato diferente de la aprobación")
    plan.update({"status": "ready_after_human_approval", "reference_status": "researcher_reviewed",
                 "options_status": "pilot_verified", "researcher_protocol_rationale": decision["protocol_rationale"]})
    output.mkdir(parents=True)
    reference_dir = output / "references"
    reference_dir.mkdir()
    hashes = {}
    for case, ref in refs.items():
        target = reference_dir / f"{case}.json"
        atomic_json(target, ref)
        hashes[case] = sha(target)
    plan["reference_sha256"] = hashes
    atomic_json(output / "plan.json", plan)
    atomic_json(output / "provenance.json", {"decisions_sha256": sha(decisions),
                                              "schemas_sha256": sha(schemas_path),
                                              "selection_sha256": sha(selection_path),
                                              "source_commit": json.loads(selection_path.read_text())["upstream_commit"],
                                              "approval_source": decision["approval_source"],
                                              "approval_scope": decision["approval_scope"],
                                              "protocol_sha256": sha(PROTOCOL),
                                              "code_sha256": plan["code_sha256"],
                                              "reference_sha256": hashes,
                                              "plan_sha256": hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest(),
                                              "status": "frozen_not_executed"})
    return {"plan": str(output / "plan.json"), "references": len(hashes),
            "status": "frozen_not_executed"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, required=True)
    parser.add_argument("--decisions", type=Path, required=True)
    parser.add_argument("--schemas", type=Path, required=True)
    parser.add_argument("--selection", type=Path, default=ROOT / "runs/revision-v2/rschema-candidatos-v2/manifest.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--approve", action="store_true", required=True)
    args = parser.parse_args()
    print(json.dumps(freeze(args.candidates, args.decisions, args.schemas, args.selection, args.output)))
