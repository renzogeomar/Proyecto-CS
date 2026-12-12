"""Copia seis fichas privadas y registra los criterios expresamente aprobados."""

import argparse
import hashlib
import json
from pathlib import Path

from campaign_v2 import PROTOCOL
from pilot_ollama import ROOT, atomic_json
from recalculate_reference_v2 import recalculate
from select_rschema import COMMIT, HASHES, load

CASES = {
    "67552f0a13602ec03b41a7dc": {
        "textual_fds": "No se afirma unicidad diaria en el requisito; las DF PK→atributos son estructurales del esquema publicado.",
        "schema_pk_as_domain_rule": "Conservar PK publicada proyecto+inspector+fecha como referencia estructural; no imponerla como única regla semántica posible.",
        "role_aliases": "Project ID e Inspector ID comparten identidad semántica entre PK y FK; 17 apariciones físicas y 15 identidades.",
        "ambiguities": "Múltiples inspecciones del mismo proyecto e inspector en una fecha siguen siendo posibles según el texto.",
        "alternatives": "InspectionID es alternativa admisible si conserva las referencias y restricciones aplicables; su mera presencia no acredita corrección.",
    },
    "67552f0a13602ec03b41a7ee": {
        "textual_fds": "Application Number es único explícitamente; el resultado de una acción no equivale al estado actual de la solicitud.",
        "schema_pk_as_domain_rule": "Conservar claves publicadas como referencia estructural; no imponer unicidad extra para reaprobaciones.",
        "role_aliases": "Las FK publicadas conservan entidad y extremo; no se añade identidad de rol no documentada.",
        "ambiguities": "Etapas y reaprobaciones pueden requerir distinguir acciones en una misma fecha.",
        "alternatives": "ApprovalActionID es alternativa condicionada a preservar solicitud, aprobador y cada resultado.",
    },
    "67552f0a13602ec03b41a8ff": {
        "textual_fds": "La clave compuesta de teléfono por persona+número consta en el texto; no se infiere unicidad global del número.",
        "schema_pk_as_domain_rule": "Conservar claves publicadas y probar aparte la actualización en cascada requerida.",
        "role_aliases": "Driver ID y User ID son roles diferentes; ambos referencian Personnel ID por igualdad de valor FK, no por identidad global o DF.",
        "ambiguities": "No se añade unicidad global del teléfono ni cardinalidad de conductor no expresada.",
        "alternatives": "Variaciones de nombres y tablas se revisarán por equivalencia semántica y conservación de roles.",
    },
    "67552f0a13602ec03b41a938": {
        "textual_fds": "Permisos y rol del operador son requisitos textuales válidos; no se inventan DF ni reglas de autorización.",
        "schema_pk_as_domain_rule": "Conservar PK del esquema publicado solo como referencia estructural.",
        "role_aliases": "User ID permanece como rol de Operator.ID con FK explícita.",
        "ambiguities": "Operaciones simultáneas podrían colisionar con la clave temporal publicada.",
        "alternatives": "OperationID y atributos de permiso/rol respaldados por texto requieren auditoría, no penalización automática.",
    },
    "67552f0b13602ec03b41aaec": {
        "textual_fds": "No se deriva fórmula de elegibilidad desde resultados de examen.",
        "schema_pk_as_domain_rule": "Conservar PK de inscripción publicada como referencia estructural, sin asumir una sola inscripción vitalicia.",
        "role_aliases": "Student ID y Course ID repetidos en FK comparten identidad con sus entidades referenciadas.",
        "ambiguities": "El requisito no resuelve si se permiten reinscripciones por periodo.",
        "alternatives": "RegistrationID o periodo académico son alternativas condicionadas a preservar estudiante, curso y eventos de inscripción.",
    },
    "67552f0a13602ec03b41a7c8": {
        "textual_fds": "Storage Time figura en el texto aunque falta en el esquema; no se inventa fórmula de rendimiento departamental.",
        "schema_pk_as_domain_rule": "Conservar PK y FK publicadas como referencia estructural.",
        "role_aliases": "Producer Employee ID y Salesperson Employee ID son roles distintos hacia Employee ID.",
        "ambiguities": "Eventos simultáneos podrían necesitar claves individuales; la referencia no contiene Storage Time.",
        "alternatives": "Identificadores de producción y venta son alternativas si conservan sus cantidades, empleados, tiempos y FK.",
    },
}
APPROVAL_QUOTE = ("Apruebo los seis criterios de revisión de RSchema y la metodología sin especialistas. "
                  "La suite local de la fase 06.1 obtuvo 177 pruebas aprobadas, 25 omitidas y 144 subpruebas "
                  "aprobadas. Prepara el prompt para congelar las referencias y verificar el protocolo definitivo, "
                  "sin iniciar todavía las inferencias.")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(candidates, schemas_path, selection_path, output, *, ddl_path=None):
    output = output.resolve()
    if output.exists() or not output.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        raise ValueError("Destino privado nuevo bajo V2 obligatorio")
    manifest = json.loads(selection_path.read_text())
    selected = manifest["selection"]["six"]
    if len(selected) != 6 or len(set(selected)) != 6 or set(selected) != set(CASES):
        raise ValueError("Selección de seis casos distinta")
    if manifest["upstream_commit"] != COMMIT or manifest["source_sha256"] != HASHES:
        raise ValueError("Procedencia RSchema distinta del manifiesto fijado")
    originals = load(schemas_path)
    ddl_status = "missing_not_used_for_six_reference_content"
    if ddl_path is not None:
        load(ddl_path)
        ddl_status = "sha256_verified"
    source_rows, copies = [], []
    for case in selected:
        candidate_path = candidates / f"{case}.json"
        candidate = json.loads(candidate_path.read_text())
        original = originals[case]
        if candidate["case"] != case or candidate["reference_level"] != "semantic_v2":
            raise ValueError(f"Candidato incorrecto: {case}")
        question_hash = hashlib.sha256(original["question"].encode()).hexdigest()
        schema_hash = hashlib.sha256(json.dumps(original["answer"], sort_keys=True,
                                               ensure_ascii=False).encode()).hexdigest()
        if (candidate["question"] != original["question"] or candidate["published_schema"] != original["answer"]
                or candidate["question_sha256"] != question_hash
                or candidate["published_schema_sha256"] != schema_hash):
            raise ValueError(f"Requisito o esquema publicado modificado: {case}")
        if recalculate(candidate) != candidate:
            raise ValueError(f"Propiedades matemáticas candidatas obsoletas: {case}")
        reviewed = json.loads(json.dumps(candidate))
        reviewed["researcher_decisions"] = {**CASES[case], "approval": True}
        reviewed["review_status"] = "six_criteria_approved_protocol_pending"
        reviewed["review_provenance"] = {"researcher": "Renzo Geomar Mamani Quispe",
                                          "source": "user_supplied_phase07_instruction",
                                          "scope": "six_case_criteria_and_ai_assisted_methodology_only",
                                          "no_independent_specialists": True}
        if recalculate(reviewed) != reviewed:
            raise ValueError(f"Recálculo posterior distinto: {case}")
        source_rows.append({"case": case, "candidate_sha256": sha(candidate_path),
                            "question_sha256": question_hash, "published_schema_sha256": schema_hash})
        copies.append((case, reviewed))
    output.mkdir(parents=True)
    choices = {}
    for case, reviewed in copies:
        target = output / f"{case}.json"
        atomic_json(target, reviewed)
        original_card = (candidates / f"{case}.md").read_text()
        (output / f"{case}.md").write_text(original_card + "\n## Criterios aprobados por el investigador\n\n"
            + "\n".join(f"- **{key}:** {value}" for key, value in CASES[case].items())
            + "\n\nAprobación limitada a estos criterios. Protocolo y ejecución pendientes.\n")
        choices[case] = {"approved": True, "candidate_sha256": sha(target),
                         "rationale": CASES[case]["schema_pk_as_domain_rule"] + " " + CASES[case]["alternatives"]}
    decisions = {"researcher": "Renzo Geomar Mamani Quispe",
                 "approval_source": "user_supplied_phase07_instruction", "approval_quote": APPROVAL_QUOTE,
                 "approval_scope": "six_case_criteria_and_ai_assisted_methodology_only",
                 "methodology_without_specialists_approved": True,
                 "protocol_approved": False, "protocol_rationale": None,
                 "protocol_approval_source": None,
                 "protocol_sha256": sha(PROTOCOL) if PROTOCOL.exists() else None,
                 "campaign_execution_authorized": False, "cases": choices}
    atomic_json(output / "decisiones-investigador.json", decisions)
    atomic_json(output / "manifest.json", {"status": "six_criteria_approved_protocol_pending",
        "source_commit": COMMIT, "source_sha256": HASHES,
        "selection_manifest_sha256": sha(selection_path), "annotation_ddl_status": ddl_status,
        "rows": [{**row, "reviewed_sha256": choices[row["case"]]["candidate_sha256"]} for row in source_rows],
        "decisions_sha256": sha(output / "decisiones-investigador.json")})
    return {"cases": 6, "protocol_approved": False, "execution_authorized": False,
            "annotation_ddl_status": ddl_status}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", type=Path, required=True)
    parser.add_argument("--schemas", type=Path, required=True)
    parser.add_argument("--ddl", type=Path)
    parser.add_argument("--selection", type=Path, default=ROOT / "runs/revision-v2/rschema-candidatos-v2/manifest.json")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.candidates, args.schemas, args.selection, args.output, ddl_path=args.ddl)))
