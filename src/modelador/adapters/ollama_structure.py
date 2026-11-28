"""Límites del formato y observación incremental de atributos en Ollama."""

import json
from collections.abc import Mapping

ARRAY_LIMITS = {
    "attributes": 64, "functional_dependencies": 128, "entities": 64,
    "relationships": 128, "assumptions": 32, "tables": 64, "dictionary": 64,
    "columns": 64, "primary_key": 64, "determinant": 64, "dependent": 64,
    "notes": 32,
}
UNIQUE_ATTRIBUTES = {"attributes", "columns", "primary_key", "determinant", "dependent"}
REPEAT_THRESHOLD = 4
DUPLICATE_ATTRIBUTES = "attributes_duplicate"
ARRAY_LIMIT = "ollama_array_limit"
DEGENERATE = "ollama_degenerate_output"


def bounded_schema(schema, *, array_limits=True, unique=True):
    """Refuerza únicamente arreglos conocidos de los esquemas de agentes."""
    if schema is None:
        return None

    def visit(node, field=None):
        if not isinstance(node, Mapping):
            return node
        result = dict(node)
        if node.get("type") == "array" and field in ARRAY_LIMITS:
            if array_limits:
                result["maxItems"] = min(node.get("maxItems", ARRAY_LIMITS[field]), ARRAY_LIMITS[field])
            if unique and field in UNIQUE_ATTRIBUTES:
                result["uniqueItems"] = True
        if isinstance(node.get("properties"), Mapping):
            result["properties"] = {name: visit(child, name) for name, child in node["properties"].items()}
        if isinstance(node.get("items"), Mapping):
            result["items"] = visit(node["items"])
        return result

    return visit(schema)


class AttributeStream:
    """Cuenta cadenas completas del arreglo raíz, sin analizar fragmentos dos veces."""

    def __init__(self, maximum):
        self.maximum = maximum
        self.depth = 0
        self.root_key = None
        self.expect_key = True
        self.attributes = False
        self.capture = None
        self.in_string = False
        self.escaped = False
        self.finished = False
        self.count = 0
        self.seen = set()

    @property
    def counts(self):
        return {"items": self.count, "unique": len(self.seen), "duplicates": self.count - len(self.seen)}

    def feed(self, fragment):
        for char in fragment:
            if self.finished:
                break
            if self.in_string:
                if self.capture is not None:
                    self.capture.append(char)
                if self.escaped:
                    self.escaped = False
                elif char == "\\":
                    self.escaped = True
                elif char == '"':
                    self.in_string = False
                    if self.capture is not None and (failure := self._string_complete()):
                        return failure
                continue
            if char == '"':
                self.in_string = True
                self.capture = ['"'] if (self.depth == 1 and self.expect_key) or (
                    self.depth == 2 and self.attributes
                ) else None
            elif char in "{[":
                if self.depth == 1 and self.root_key == "attributes" and char == "[":
                    self.attributes = True
                self.depth += 1
            elif char in "}]":
                self.depth -= 1
                if self.attributes and self.depth == 1:
                    self.finished = True
            elif char == "," and self.depth == 1:
                self.expect_key = True
                self.root_key = None
        return None

    def _string_complete(self):
        try:
            value = json.loads("".join(self.capture))
        except ValueError:
            self.finished = True
            return None
        if self.depth == 1:
            self.root_key = value
            self.expect_key = False
            return None
        self.count += 1
        self.seen.add(value)
        if self.count - len(self.seen) >= REPEAT_THRESHOLD:
            return DEGENERATE
        if self.count > self.maximum:
            return ARRAY_LIMIT
        return None
