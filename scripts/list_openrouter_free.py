"""Lista candidatos gratuitos de chat con JSON Schema a partir del catálogo público."""

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from urllib.parse import quote
from urllib.request import urlopen

BASE = "https://openrouter.ai/api/v1/models"
REQUIRED = {"response_format", "structured_outputs", "max_tokens"}


def get_data(url):
    with urlopen(url, timeout=15) as response:
        return json.load(response)["data"]


def is_free_structured(item):
    if not REQUIRED.issubset(item.get("supported_parameters") or []):
        return False
    prices = item.get("pricing") or {}
    try:
        return all(Decimal(str(prices[key])) == 0 for key in ("prompt", "completion"))
    except (InvalidOperation, KeyError):
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Muestra solo este identificador :free exacto")
    args = parser.parse_args(argv)
    if args.model and not args.model.endswith(":free"):
        parser.error("--model debe terminar en :free")
    try:
        models = get_data(f"{BASE}?supported_parameters=structured_outputs")
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"No se pudo consultar el catálogo público: {exc}\n")

    rows, failed = [], False
    for model in models:
        model_id = model.get("id", "")
        if not model_id.endswith(":free") or (args.model and model_id != args.model) or not is_free_structured(model):
            continue
        try:
            path = quote(model_id, safe="/:")
            endpoints = get_data(f"{BASE}/{path}/endpoints")["endpoints"]
        except (OSError, ValueError, KeyError) as exc:
            print(f"No se pudieron verificar los endpoints de {model_id}: {exc}", file=sys.stderr)
            failed = True
            continue
        providers = [
            {key: endpoint.get(key) for key in (
                "provider_name", "status", "uptime_last_30m", "supported_parameters", "max_completion_tokens",
            )}
            for endpoint in endpoints if is_free_structured(endpoint)
        ]
        if providers:
            rows.append({
                "model": model_id, "prompt_price": model["pricing"]["prompt"],
                "completion_price": model["pricing"]["completion"],
                "reasoning": model.get("reasoning"), "endpoints": providers,
            })
    print(json.dumps(sorted(rows, key=lambda item: item["model"]), ensure_ascii=False, indent=2))
    return int(failed or (args.model is not None and not rows))


if __name__ == "__main__":
    raise SystemExit(main())
