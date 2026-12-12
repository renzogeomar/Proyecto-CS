import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "revision"))

from postgres_checks import check, parse, probes  # noqa: E402

DDL = '''CREATE TABLE "curso" (
    "course_id" INTEGER NOT NULL,
    "course_name" TEXT NOT NULL,
    PRIMARY KEY ("course_id")
);
CREATE TABLE "matricula" (
    "course_id" INTEGER NOT NULL,
    "student_id" INTEGER NOT NULL,
    "grade" NUMERIC,
    PRIMARY KEY ("course_id", "student_id")
);
ALTER TABLE "matricula" ADD FOREIGN KEY ("course_id") REFERENCES "curso" ("course_id");
'''


def test_parse_reads_columns_keys_and_references():
    tables, references = parse(DDL)
    assert set(tables) == {"curso", "matricula"}
    assert tables["matricula"]["primary_key"] == ["course_id", "student_id"]
    assert [column["name"] for column in tables["matricula"]["columns"]] == ["course_id", "student_id", "grade"]
    assert tables["matricula"]["columns"][2]["nullable"] is True
    assert references == [{
        "table": "matricula", "columns": ["course_id"],
        "target": "curso", "target_columns": ["course_id"],
    }]


def test_probes_include_valid_insert_keys_foreign_keys_and_nulls():
    plan = probes(DDL)
    labels = [probe["label"] for probe in plan]
    assert "curso: inserción válida" in labels
    assert "matricula: inserción válida" in labels
    assert "curso: PK duplicada" in labels
    assert any("FK huérfana" in label for label in labels)
    assert "curso: borrado referenciado" in labels
    assert "curso: borrado referenciado" in labels
    assert any("NOT NULL incumplido" in label for label in labels)
    assert all("expected" in probe for probe in plan)


def test_probes_order_parents_before_children():
    plan = probes(DDL)
    valid = [probe["table"] for probe in plan if probe["label"].endswith("inserción válida")]
    assert valid.index("curso") < valid.index("matricula")


@pytest.mark.skipif(not os.getenv("TEST_QUOTA_DATABASE_URL"), reason="Requiere PostgreSQL de integración")
def test_check_runs_against_real_postgres():
    result = check(os.environ["TEST_QUOTA_DATABASE_URL"], DDL)
    assert result["all_passed"], [item for item in result["checks"] if not item["passed"]]
    states = {item["expected"] for item in result["checks"]}
    assert {"23505", "23503", "23502"} <= states