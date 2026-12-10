from modelador.revision_metrics import compare_fds, compare_fks


def fd(left, right):
    return {"determinant": [left], "dependent": [right]}


def test_fd_equivalence_can_differ_from_literal_score():
    base = [fd("a", "b"), fd("b", "c")]
    redundant = base + [fd("a", "c")]
    result = compare_fds(redundant, base, ["a", "b", "c"])
    assert result["equivalent"]
    assert result["literal"]["precision"] == 2 / 3
    assert not compare_fds([base[1]], base, ["a", "b", "c"])["equivalent"]


def test_foreign_key_preserves_column_pairs():
    good = {"source_table": "source", "target_table": "target",
            "columns": ["a", "b"], "referenced_columns": ["x", "y"]}
    swapped = {**good, "referenced_columns": ["y", "x"]}
    assert compare_fks([], [good], {"foreign_keys": [good]})["f1"] == 1
    assert compare_fks([], [swapped], {"foreign_keys": [good]})["f1"] == 0


def test_compiler_supports_different_names_on_foreign_key_columns():
    from modelador.sql import compile_ddl

    tables = [
        {"name": "crew", "columns": ["crew_id"], "primary_key": ["crew_id"]},
        {"name": "flight", "columns": ["flight_id", "captain_id"], "primary_key": ["flight_id"]},
    ]
    dictionary = [{"name": column, "type": "BIGINT", "nullable": False}
                  for column in ("crew_id", "flight_id", "captain_id")]
    reference = {"source_table": "flight", "target_table": "crew", "columns": ["captain_id"],
                 "referenced_columns": ["crew_id"]}
    assert compile_ddl(tables, dictionary)["foreign_keys"] == []
    result = compile_ddl(tables, dictionary, foreign_keys=[reference])
    assert 'FOREIGN KEY ("captain_id") REFERENCES "crew" ("crew_id")' in result["ddl"]
    assert result["foreign_keys"][0]["fk_origin"] == "explicit_mapping"


def test_foreign_keys_match_unambiguous_relation_aliases():
    wanted = [
        {"name": "source", "columns": ["id", "parent_id"], "primary_key": ["id"]},
        {"name": "target", "columns": ["parent_id"], "primary_key": ["parent_id"]},
    ]
    seen = [{**wanted[0], "name": "records"}, {**wanted[1], "name": "parent"}]
    edge = {"source_table": "source", "target_table": "target", "columns": ["parent_id"],
            "referenced_columns": ["parent_id"]}
    model_edge = {**edge, "source_table": "records", "target_table": "parent"}
    assert compare_fks(seen, [model_edge], {"foreign_keys": [edge], "tables": wanted})["f1"] == 1
