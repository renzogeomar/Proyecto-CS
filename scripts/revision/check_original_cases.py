"""Ejercita un diseño conservado de cada caso original en PostgreSQL."""
import argparse
import csv
import json

from corpus import ROOT
from data_checks import check

from modelador.core import audit_model
from modelador.sql import compile_ddl


def insert(table, sqlstate=None, **values):
    return dict(label=f"{table}: INSERT {values}", table=table, operation="insert", sqlstate=sqlstate, values=values)


def delete(table, **values):
    return dict(label=f"{table}: DELETE {values}", table=table, operation="delete", sqlstate="23001", values=values)


PROBES = {
    "matricula_universitaria": json.loads((ROOT / "scripts/revision/fixture_matricula.json").read_text()),
    "pedidos_tienda": [
        insert("customer", customer_id=1, customer_name="Ana"),
        insert("product", product_id=2, product_name="Libro", unit_price=50),
        insert("order", customer_id=1, order_date="2026-12-05", order_id=3),
        insert("order_id_data_3", order_id=3, product_id=2, quantity=1),
        insert("order_id_data_3", "23505", order_id=3, product_id=2, quantity=2),
        insert("order_id_data_3", "23503", order_id=3, product_id=22, quantity=1),
        insert("order_id_data_3", "23502", order_id=3, product_id=2, quantity=None),
        delete("customer", customer_id=1),
    ],
    "citas_clinica": [
        insert("specialty", specialty_id=1, specialty_name="Medicina"),
        insert("doctor", doctor_id=2, doctor_name="Luz", specialty_id=1),
        insert("patient", patient_id=3, patient_name="Rosa", patient_phone="0000000"),
        insert("room", room_id=4, room_name="Sala"),
        insert("appointment", appointment_id=5, appointment_date="2026-12-05", doctor_id=2, patient_id=3, room_id=4),
        insert("appointment", "23505", appointment_id=5, appointment_date="2026-12-05", doctor_id=2, patient_id=3, room_id=4),
        insert("appointment", "23503", appointment_id=6, appointment_date="2026-12-05", doctor_id=2, patient_id=3, room_id=44),
        insert("appointment", "23502", appointment_id=7, appointment_date=None, doctor_id=2, patient_id=3, room_id=4),
        delete("patient", patient_id=3),
    ],
}


def run(dsn):
    paper = ROOT / "paper"
    with (paper / "data/resultados_consolidados.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    evidence = {}
    for row in rows:
        if (row["configuration"], row["mode"], row["load_state"], float(row["repetition"])) != ("qwen4b", "multi", "cold", 1):
            continue
        case = row["case"]
        path = paper / "supplementary/evidencias" / row["evidence"]
        artifact = json.loads(path.read_text())["run"]["artifact"]
        evidence[case] = {"source": row["evidence"], "checks": check(dsn, artifact["ddl"], PROBES[case])}
    columns = ["employee_id", "employee_code", "name"]
    dependencies = [
        {"determinant": ["employee_id"], "dependent": ["employee_code", "name"]},
        {"determinant": ["employee_code"], "dependent": ["employee_id", "name"]},
    ]
    tables = [{"name": "employee", "columns": columns, "primary_key": ["employee_id"]}]
    audit = audit_model(columns, dependencies, tables)
    dictionary = [{"name": name, "type": "TEXT", "nullable": False} for name in columns]
    ddl = compile_ddl(tables, dictionary, audit=audit)["ddl"]
    evidence["clave_alternativa_control"] = {
        "ddl": ddl,
        "checks": check(dsn, ddl, [
            insert("employee", employee_id="e1", employee_code="c1", name="Ana"),
            insert("employee", "23505", employee_id="e2", employee_code="c1", name="Luz"),
        ]),
    }
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dsn")
    args = parser.parse_args()
    results = run(args.dsn)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    raise SystemExit(0 if all(probe["passed"] for item in results.values() for probe in item["checks"]) else 1)
