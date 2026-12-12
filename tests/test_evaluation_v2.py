"""Casos matemáticos y de alineación para el evaluador aislado."""

from modelador.evaluation_v2 import (
    compiled_foreign_keys,
    evaluate_fds,
    evaluate_foreign_keys,
    frozen_table_contract,
    retrospective_pair,
)


def rule(left, right):
    return {"determinant": left, "dependent": right}


def table(name, columns, key):
    return {"name": name, "columns": columns, "primary_key": key}


def fk(source, columns, target, referenced):
    return {"source_table": source, "columns": columns, "target_table": target,
            "referenced_columns": referenced}


def test_equivalent_distinct_covers_and_redundancy():
    reference = [rule(["a"], ["b"]), rule(["b"], ["c"])]
    predicted = [rule(["a"], ["b", "c"]), rule(["b"], ["c"]), rule(["a"], ["b"])]
    result = evaluate_fds(reference, predicted, ["a", "b", "c"])
    assert result["equivalent"] is True
    assert result["literal_precision"] == 2 / 3
    assert result["entailment_precision"] == result["entailment_recall"] == 1
    assert result["predicted_count"] == 3


def test_stronger_weaker_and_composite_determinant():
    reference = [rule(["a"], ["b"])]
    stronger = [rule(["a"], ["b"]), rule(["b"], ["a"])]
    result = evaluate_fds(reference, stronger, ["a", "b"])
    assert result["equivalent"] is False
    assert result["entailment_precision"] == 0.5
    assert result["entailment_recall"] == 1
    weaker = evaluate_fds([rule(["a"], ["b"])], [rule(["a", "b"], ["b"])], ["a", "b"])
    assert weaker["equivalent"] is False
    assert weaker["entailment_recall"] == 0
    composite = evaluate_fds([rule(["a", "b"], ["c"])], [rule(["a", "b"], ["c"])], ["a", "b", "c"])
    assert composite["equivalent"] is True


def test_fd_missing_empty_invalid_and_universe():
    assert evaluate_fds(None, [], ["a"])["status"] == "reference_absent"
    assert evaluate_fds([], None, ["a"])["status"] == "prediction_absent"
    empty = evaluate_fds([], [], ["a"])
    assert empty["equivalent"] is True and empty["literal_precision"] == 0
    assert empty["entailment_precision"] is None
    assert evaluate_fds([rule(["a"], ["b"])], [], ["a", "b"])["entailment_recall"] == 0
    assert evaluate_fds([], [], ["a"], predicted_universe=["b"])["status"] == "universe_mismatch"
    assert evaluate_fds([rule(["a"], ["x"])], [], ["a"])["status"] == "invalid_input"
    assert evaluate_fds("bad", [], ["a"])["status"] == "invalid_input"


def test_fk_correct_missing_extra_wrong_target_and_empty():
    tables = [table("orders", ["order_id", "customer_id", "product_id"], ["order_id"]),
              table("customers", ["customer_id"], ["customer_id"]),
              table("products", ["product_id"], ["product_id"])]
    reference = [{"source_key": ["order_id"], "target_key": ["customer_id"]}]
    correct = fk("orders", ["customer_id"], "customers", ["customer_id"])
    wrong = fk("orders", ["product_id"], "products", ["product_id"])
    assert evaluate_foreign_keys(reference, [correct], tables)["exact"] is True
    missing = evaluate_foreign_keys(reference, [], tables)
    assert (missing["tp"], missing["fn"], missing["recall"]) == (0, 1, 0)
    extra = evaluate_foreign_keys(reference, [correct, wrong], tables)
    assert (extra["tp"], extra["fp"], extra["f1"]) == (1, 1, 2 / 3)
    assert evaluate_foreign_keys(reference, [wrong], tables)["exact"] is False
    no_fk = evaluate_foreign_keys([], [], tables)
    assert no_fk["exact"] is True and no_fk["precision"] is None and no_fk["f1"] is None
    assert evaluate_foreign_keys(None, [], tables)["status"] == "reference_absent"
    assert evaluate_foreign_keys(reference, None, tables)["status"] == "prediction_absent"


def test_fk_composite_order_and_ambiguous_alignment():
    tables = [table("items", ["order_id", "line_id", "shipment_id"], ["shipment_id"]),
              table("shipments", ["order_id", "line_id"], ["order_id", "line_id"])]
    reference = [{"source_key": ["shipment_id"], "target_key": ["order_id", "line_id"]}]
    correct = fk("items", ["order_id", "line_id"], "shipments", ["order_id", "line_id"])
    swapped = fk("items", ["line_id", "order_id"], "shipments", ["order_id", "line_id"])
    assert evaluate_foreign_keys(reference, [correct], tables)["exact"] is True
    assert evaluate_foreign_keys(reference, [swapped], tables)["exact"] is False
    duplicate = tables + [table("other", ["order_id", "line_id"], ["order_id", "line_id"])]
    assert evaluate_foreign_keys(reference, [correct], duplicate)["status"] == "adjudication_required"


def test_compiled_fk_is_read_from_ddl_not_inferred_from_metadata():
    ddl = 'ALTER TABLE "items" ADD FOREIGN KEY ("order_id", "line_id") REFERENCES "shipments" ("order_id", "line_id") ON DELETE RESTRICT;'
    parsed = compiled_foreign_keys(ddl)
    assert parsed == [fk("items", ["order_id", "line_id"], "shipments", ["order_id", "line_id"]) | {"fk_origin": "compiled_ddl"}]
    assert compiled_foreign_keys(None) is None


def test_retrospective_and_frozen_contract_use_same_input():
    attrs = ["a", "b"]
    raw = [rule(["a"], ["b"])]
    proposed = [table("ab", attrs, ["a"])]
    pair = retrospective_pair({"analysis": {"attributes": attrs, "functional_dependencies": raw}, "tables": proposed})
    assert pair["status"] == "evaluable"
    assert pair["original"]["valid_3nf"] is True
    seen = []

    def builder(frozen_attrs, frozen_rules):
        seen.append((frozen_attrs, frozen_rules))
        return proposed

    future = frozen_table_contract(attrs, raw, builder)
    assert future["proposal"]["valid_3nf"] is True
    assert seen == [(('a', 'b'), ((('a',), 'b'),))]
