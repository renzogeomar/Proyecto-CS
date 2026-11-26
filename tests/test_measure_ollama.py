import csv
import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import _bootstrap  # noqa: F401

from scripts.measure_ollama import prepare_model, sample


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        self.client = SimpleNamespace(
            model="modelo:4b", context_length=4096, think=False, options={"num_ctx": 4096, "seed": 42},
        )
        self.tag = {"name": self.client.model, "digest": "id-modelo", "size": 1024}
        self.resident = {**self.tag, "context_length": 4096}
        self.metadata = {}

    def test_cold_unloads_requested_model_and_verifies_empty_residency(self):
        replies = [
            {"version": "0.40"}, {"models": [self.tag]}, {"models": [self.resident]},
            {"done": True, "done_reason": "unload"}, {"models": []}, {"models": []},
        ]
        with patch("scripts.measure_ollama.request_json", side_effect=replies) as api:
            prepare_model(self.client, "cold", self.metadata)
        self.assertEqual(api.call_args_list[3].args[2]["keep_alive"], 0)
        self.assertEqual(self.metadata["model_digest"], self.tag["digest"])
        self.assertEqual(self.metadata["residents_before_benchmark"], [])

    def test_warm_uses_benchmark_context_and_records_warmup_separately(self):
        replies = [
            {"version": "0.40"}, {"models": [self.tag]}, {"models": []},
            {"done": True, "eval_count": 3}, {"models": [self.resident]},
        ]
        with patch("scripts.measure_ollama.request_json", side_effect=replies) as api:
            prepare_model(self.client, "warm", self.metadata)
        warmup = api.call_args_list[3].args[2]
        self.assertEqual(warmup["options"], {"num_ctx": 4096, "seed": 42, "num_predict": 8})
        self.assertEqual(self.metadata["warmup"]["eval_count"], 3)
        self.assertEqual(self.metadata["residents_before_benchmark"], [self.resident])

    def test_unrelated_models_are_left_loaded_and_invalidate_the_setup(self):
        other = {**self.resident, "name": "otro:4b", "digest": "otra-revision"}
        replies = [{"version": "0.40"}, {"models": [self.tag]}, {"models": [other]}]
        with patch("scripts.measure_ollama.request_json", side_effect=replies) as api:
            with self.assertRaisesRegex(ValueError, "otros modelos cargados"):
                prepare_model(self.client, "cold", self.metadata)
        self.assertEqual(api.call_count, 3)
        self.assertEqual(self.metadata["residents_before_setup"], [other])

    def test_resource_sample_keeps_all_four_measurements(self):
        stop, ready = Event(), Event()
        stop.set()
        gpu = {"gpu_index": 0, "vram_used_mib": 3100, "vram_total_mib": 6144, "gpu_percent": 83}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "resources.csv"
            with (
                patch("scripts.measure_ollama.cpu_ticks", side_effect=[(100, 60), (200, 110)]),
                patch("scripts.measure_ollama.ram_mib", return_value=(7800, 15155)),
                patch("scripts.measure_ollama.gpu_rows", return_value=[gpu]),
            ):
                sample(path, self.client.model, stop, ready)
            with path.open(newline="", encoding="utf-8") as handle:
                row, = csv.DictReader(handle)
        self.assertTrue(ready.is_set())
        self.assertEqual(row["model"], self.client.model)
        self.assertEqual((row["cpu_percent"], row["ram_used_mib"], row["vram_used_mib"], row["gpu_percent"]),
                         ("50.0", "7800", "3100", "83"))
