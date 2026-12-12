"""Selecciona casos de RSchema para la primera etapa externa."""
import argparse
import json
from pathlib import Path
from random import Random


def sample_corpus(corpus):
    seed = 42
    per_authority = 3
    max_attributes = 25
    max_chars = 2200
    rng = Random(seed)
    selected = []
    for authority in ("keys_projected", "unscored"):
        eligible = [
            case for case in corpus["cases"]
            if case["corpus"] == "rschema" and case["has_published_ddl"]
            and case["expected"]["fd_authority"] == authority
            and case["expected"]["foreign_keys_complete"]
            and 0 < len(case["expected"]["attributes"]) <= max_attributes
            and len(case["requirements"]["en"]) <= max_chars
        ]
        selected.extend(rng.sample(sorted(eligible, key=lambda case: case["id"]), per_authority))
    return {
        **corpus,
        "selection": {
            "seed": seed, "cases_per_authority": per_authority, "max_attributes": max_attributes,
            "max_requirement_chars": max_chars, "language": "en",
            "requires_published_ddl_and_parseable_reference": True,
        },
        "cases": selected,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    args = parser.parse_args()
    corpus = json.loads(args.corpus.read_text())
    print(json.dumps(sample_corpus(corpus), ensure_ascii=False, indent=2))
