"""Regresiones del análisis del artículo, sin servicios externos."""

import csv
import unittest
from collections import Counter

from analizar_resultados import describe, rows, summarize
from consolidar_resultados import PAPER, aggregate


class ArticleAnalysisTests(unittest.TestCase):
    def test_missing_values_are_not_zero(self):
        self.assertIsNone(aggregate([None, None]))
        self.assertEqual(aggregate([None, 0]), 0)
        self.assertEqual(describe([None])["n"], 0)
        self.assertIsNone(describe([None])["mean"])

    def test_single_value_has_no_sample_deviation(self):
        self.assertIsNone(describe([3])["sd"])
        self.assertIsNone(describe([3])["iqr"])
        self.assertEqual(describe([1, 2, 3, 4])["iqr"], 1.5)

    def test_failure_latencies_are_separate(self):
        data = rows()
        stats = summarize([r for r in data if r["repetition"] == 1], ["configuration"])
        deep = next(r for r in stats if r["configuration"] == "deepseek-estandar")
        self.assertEqual(deep["seconds_success_n"], 0)
        self.assertEqual(deep["seconds_failure_n"], 12)
        self.assertIsNone(deep["seconds_success_mean"])
        self.assertEqual(deep["timeouts"], 0)

    def test_raw_and_standard_are_distinct(self):
        data = rows()
        self.assertEqual(sum(r["configuration"] == "deepseek-raw" for r in data), 17)
        self.assertEqual(
            sum(r["configuration"] == "deepseek-estandar" for r in data), 17
        )
        self.assertNotIn("qwen3:4b", {r["model"] for r in data})

    def test_interruption_not_included(self):
        self.assertEqual(len(rows()), 68)
        self.assertNotIn("cancelled", {r["status"] for r in rows()})
        with (PAPER / "evidencias/exclusiones.csv").open() as f:
            excluded = list(csv.DictReader(f))
        self.assertEqual(sum(r["reason"] == "KeyboardInterrupt" for r in excluded), 1)

    def test_cpu_initial_missingness_preserved(self):
        data = rows()
        self.assertEqual(
            sum(r["resource_samples"] - r["cpu_percent_n"] for r in data), 22
        )
        self.assertEqual(sum(r["resource_samples"] for r in data), 5466)
        self.assertTrue(
            all(r["cpu_after_first_n"] == r["resource_samples"] - 1 for r in data)
        )

    def test_rejected_semantic_metrics_are_additional(self):
        data = rows()
        rejected = [
            r
            for r in data
            if r["configuration"] == "deepseek-raw" and not r["integral_success"]
        ]
        self.assertEqual(len(rejected), 4)
        self.assertTrue(all(r["fd_precision"] is None for r in rejected))
        with (PAPER / "data/semantica_adicional.csv").open() as f:
            posthoc = {r["run_id"]: r for r in csv.DictReader(f)}
        self.assertTrue(
            all(posthoc[r["run_id"]]["posthoc_precision"] == "1.0" for r in rejected)
        )
        self.assertTrue(all(r["local_preservation"] is False for r in rejected))

    def test_expected_pending_combinations(self):
        with (PAPER / "tables/combinaciones_pendientes.csv").open() as f:
            missing = list(csv.DictReader(f))
        self.assertEqual(Counter(r["repetition"] for r in missing), {"2": 28, "3": 48})

    def test_reading_booleans_does_not_use_string_truthiness(self):
        self.assertEqual(sum(r["integral_success"] for r in rows()), 43)
        self.assertTrue(all(isinstance(r["integral_success"], bool) for r in rows()))


if __name__ == "__main__":
    unittest.main()
