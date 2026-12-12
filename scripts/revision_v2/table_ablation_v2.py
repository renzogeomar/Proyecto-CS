"""Rama de tablas LLM con atributos y DF congeladas; no incluye referencias."""

import json

from jsonschema import validate

from modelador.evaluation_v2 import digest, frozen_table_contract, recover_proposal

TABLE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["tables"],
                "properties": {"tables": {"type": "array", "minItems": 1, "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["name", "columns", "primary_key"],
                    "properties": {"name": {"type": "string"},
                                   "columns": {"type": "array", "items": {"type": "string"}},
                                   "primary_key": {"type": "array", "items": {"type": "string"}}}}}}}


def run_pair(record, call):
    """Una llamada LLM solo para tablas; la síntesis consume los mismos insumos."""
    proposal = recover_proposal(record["run"])
    analysis = proposal.get("analysis") or {}
    attrs, fds = analysis.get("attributes"), analysis.get("functional_dependencies")
    if attrs is None or fds is None:
        return {"status": "not_evaluable", "reason": "frozen_attributes_or_fds_absent"}
    frozen = {"attributes": attrs, "functional_dependencies": fds}
    response = call(
        "Genera solo tablas relacionales con name, columns y primary_key. Devuelve JSON estricto. "
        "Usa exclusivamente los atributos y DF dados; no inventes atributos ni DF.",
        json.dumps(frozen, ensure_ascii=False, sort_keys=True), TABLE_SCHEMA)
    validate(response, TABLE_SCHEMA)
    pair = frozen_table_contract(attrs, fds, lambda _attrs, _fds: response["tables"])
    return {"status": "evaluable", "source_status": proposal["status"],
            "frozen_input_sha256": digest(frozen), "pair": pair,
            "llm_call_count": 1, "reference_in_prompt": False}
