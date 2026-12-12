"""Extrae seis DDL aceptados y fixtures sintéticos compatibles, sin ejecutar SQL."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from complementary_pilot_v2 import ORDER
from pilot_ollama import ROOT, atomic_json

from modelador.adapters.postgres import ddl_statements
from modelador.evaluation_v2 import compiled_foreign_keys


def value(sql_type, number, label):
    if sql_type == "UUID":
        return f"00000000-0000-4000-8000-{number:012d}"
    if sql_type in ("BIGINT", "INTEGER"):
        return number
    if sql_type == "TEXT":
        return f"{label}-{number}"
    raise ValueError(f"Tipo de identificador no previsto: {sql_type}")


def fixture(artifact):
    tables = artifact["tables"]
    by_key = {tuple(sorted(table["primary_key"])): table for table in tables}
    wanted = {("professor_id",), ("student_id",), ("course_id",), ("course_id", "student_id")}
    if set(by_key) != wanted or len(tables) != 4:
        raise ValueError("Esquema distinto del caso matrícula del piloto")
    professor, student, course, enrollment = (by_key[key]["name"] for key in
        (("professor_id",), ("student_id",), ("course_id",), ("course_id", "student_id")))
    dictionary = {item["name"]: item for item in artifact["dictionary"]}
    ids = {field: [value(dictionary[field]["type"], n, field) for n in (1, 2, 999)]
           for field in ("professor_id", "student_id", "course_id")}
    pid, sid, cid = (ids[field] for field in ("professor_id", "student_id", "course_id"))
    ops = [
        {"table": professor, "values": {"professor_id": pid[0], "professor_name": "Ana"}, "expected_sqlstate": None},
        {"table": student, "values": {"student_id": sid[0], "student_name": "Luis"}, "expected_sqlstate": None},
        {"table": course, "values": {"course_id": cid[0], "course_name": "BD", "professor_id": pid[0]}, "expected_sqlstate": None},
        {"table": course, "values": {"course_id": cid[1], "course_name": "Redes", "professor_id": pid[0]}, "expected_sqlstate": None},
        {"table": enrollment, "values": {"student_id": sid[0], "course_id": cid[0], "grade": 17}, "expected_sqlstate": None},
        {"table": enrollment, "values": {"student_id": sid[0], "course_id": cid[1], "grade": 15}, "expected_sqlstate": None},
        {"table": student, "values": {"student_id": sid[0], "student_name": "Otra"}, "expected_sqlstate": "23505"},
        {"table": enrollment, "values": {"student_id": sid[0], "course_id": cid[0], "grade": 19}, "expected_sqlstate": "23505"},
        {"table": course, "values": {"course_id": cid[2], "course_name": "Sin docente", "professor_id": pid[2]}, "expected_sqlstate": "23503"},
        {"table": enrollment, "values": {"student_id": sid[2], "course_id": cid[0], "grade": 12}, "expected_sqlstate": "23503"},
        {"table": enrollment, "values": {"student_id": sid[0], "course_id": cid[2], "grade": 12}, "expected_sqlstate": "23503"},
        {"table": student, "values": {"student_id": None, "student_name": "Sin ID"}, "expected_sqlstate": "23502"},
    ]
    if dictionary["grade"]["nullable"] is False:
        ops.append({"table": enrollment, "values": {"student_id": sid[1], "course_id": cid[0],
                                                 "grade": None}, "expected_sqlstate": "23502"})
    return ops


def extract(selection_path, output):
    output = output.resolve()
    if not output.is_relative_to((ROOT / "runs/revision-v2").resolve()) or output.exists():
        raise ValueError("Destino nuevo bajo V2 obligatorio")
    selection = json.loads(selection_path.read_text())
    if set(selection) != set(ORDER):
        raise ValueError("Selección no contiene exactamente seis puestos")
    output.mkdir(parents=True)
    rows = []
    for slot in ORDER:
        source = ROOT / selection[slot]["source"]
        if hashlib.sha256(source.read_bytes()).hexdigest() != selection[slot]["sha256"]:
            raise ValueError("Registro piloto modificado")
        record = json.loads(source.read_text())
        if record["run"]["status"] != "ok":
            raise ValueError("Solo se extraen diseños aceptados")
        artifact = record["run"]["artifact"]
        ddl = artifact["ddl"]
        ddl_statements(ddl)
        compiled = compiled_foreign_keys(ddl)
        predicted = artifact["foreign_keys"]
        def key(item):
            return (item["source_table"], tuple(item["columns"]),
                    item["target_table"], tuple(item["referenced_columns"]))
        if {key(x) for x in compiled} != {key(x) for x in predicted}:
            raise ValueError("FK compiladas distintas de las derivadas")
        if re.search(r"\bUNIQUE\s*\(|\bCREATE\s+UNIQUE\s+INDEX\b", ddl, re.I):
            raise ValueError("UNIQUE alternativa requiere fixture específico")
        operations = fixture(artifact)
        (output / f"{slot}.sql").write_text(ddl)
        atomic_json(output / f"{slot}-operations.json", operations)
        rows.append({"slot": slot, "source": selection[slot]["source"],
                     "source_sha256": selection[slot]["sha256"],
                     "ddl_sha256": hashlib.sha256(ddl.encode()).hexdigest(),
                     "operations": len(operations), "compiled_fk_count": len(compiled),
                     "compiled_fk_matches_derived": True,
                     "alternative_unique_count": 0, "status": "prepared_not_executed"})
    manifest = {"accepted_designs": len(rows), "distinct_ddl": len({row["ddl_sha256"] for row in rows}),
                "rows": rows, "postgres_status": "not_executed"}
    atomic_json(output / "manifest.json", manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = extract(args.selection, args.output)
    print(json.dumps({"accepted_designs": result["accepted_designs"], "distinct_ddl": result["distinct_ddl"],
                      "postgres_status": result["postgres_status"]}))


if __name__ == "__main__":
    main()
