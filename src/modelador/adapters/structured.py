"""Utilidades de validación de salidas estructuradas."""

from jsonschema import Draft202012Validator


def schema_validator(schema):
    if schema is None:
        return None
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def reject_constant(value):
    raise ValueError(f"Constante fuera de JSON: {value}")


def looks_incomplete(source, failure):
    tail = source[failure.pos:].strip()
    return (
        not tail or failure.msg.startswith("Unterminated string")
        or (failure.msg == "Expecting value" and any(token.startswith(tail) for token in ("true", "false", "null")))
    )
