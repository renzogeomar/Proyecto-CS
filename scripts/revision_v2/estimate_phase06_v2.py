"""Escenarios de duración derivados del piloto; no ejecuta modelos ni SQL."""

import argparse
import json
from pathlib import Path

from pilot_ollama import ROOT, atomic_json


def estimate(source):
    base = json.loads(source.read_text())
    design = base["design_hours"]
    preload = base["preparation_hours"]
    scenarios = []
    for multiplier in (1.0, 1.5, 2.0):
        scenarios.append({"factor_on_observed_design": multiplier,
                          "main_design_hours": round(design * multiplier, 4),
                          "observed_preparation_extrapolation_hours": preload,
                          "main_plus_preparation_hours": round(design * multiplier + preload, 4)})
    return {"status": "descriptive_and_hypothetical_not_campaign_result",
            "basis": base["method"], "main_scenarios": scenarios,
            "preloads": {"nominal_calls": 144, "observed_extrapolation_hours": preload,
                         "not_hard_bounded": True},
            "postgresql_hypothetical": [{"seconds_per_design_assumed": seconds,
                                         "hours_for_144": round(144 * seconds / 3600, 4)}
                                        for seconds in (4, 10, 30)],
            "prospective_ablation": {"extra_table_llm_calls_max": 144,
                "hypothetical_hours": [{"seconds_per_call_assumed": seconds,
                                        "hours_for_144": round(144 * seconds / 3600, 4)}
                                       for seconds in (20, 60, 300)]},
            "cold_warm_performance_example": {"designs": 48,
                "naive_pilot_mean_hours": round(design / 3, 4),
                "hard_design_budget_hours": 24.0,
                "warning": "Solo extrapolación ilustrativa; latencias cold y casos externos desconocidas."},
            "deepseek_sensitivity_example": {"designs": 8,
                "hypothetical_hours": [{"seconds_per_design_assumed": seconds,
                                        "hours_for_8": round(8 * seconds / 3600, 4)}
                                       for seconds in (300, 900, 1800)],
                "hard_design_budget_hours": 4.0},
            "main_hard_design_budget_hours": 72.0,
            "hard_budget_excludes": ["preloads", "PostgreSQL", "ablation", "performance", "sensitivity",
                                     "pauses", "errors_and_retries"],
            "limitations": base["limitations"] + ["No hay latencia SQL medida para los seis DDL.",
                "Los segundos hipotéticos de SQL y ablación no son estimaciones empíricas."]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    target = args.output.resolve()
    if target.exists() or not target.is_relative_to((ROOT / "runs/revision-v2").resolve()):
        parser.error("Salida nueva bajo runs/revision-v2 obligatoria")
    atomic_json(target, estimate(args.source))
    print(json.dumps({"status": "derived_no_inference", "output": str(target)}))
