import csv
import json
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path

import _bootstrap  # noqa: F401

from scripts.analyze_benchmark import (
    MATRIX_OPTIONS,
    aggregate,
    case_samples,
    collect,
    failure_diagnostics,
    report,
    select_matrix,
)


class AnalyzeBenchmarkTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "evidence"
        self.root.mkdir()
        self.output = Path(temp.name) / "report"

    def measurement(self, key, *, seconds=10, status="ok", error=None, thermal="warm",
                    profile=None, timeout=300, digest="revision", requirements="Caso", coder="ok", limits=None):
        directory = self.root / "deepseek" / key
        benchmark = directory / "benchmark"
        benchmark.mkdir(parents=True)
        options = {"num_ctx": 4096, "think": False, "temperature": 0.0, "seed": 42,
                   "timeout_seconds": timeout, "num_predict": 1536}
        if profile:
            options["deepseek_profile"] = profile
        model = "deepseek-r1:8b"
        if thermal:
            metadata = {"thermal": thermal, "model": model, "case": "reference", "mode": "multi",
                        "model_digest": digest, "ollama_version": "0.40", "ollama_options": options}
            if limits is not None:
                metadata["ollama_limits"] = limits
            (directory / "experiment.json").write_text(json.dumps(metadata), encoding="utf-8")
        (directory / "resources.csv").write_text(
            "model,cpu_percent,ram_used_mib,ram_total_mib,gpu_index,vram_used_mib,vram_total_mib,gpu_percent\n"
            f"{model},,6400,16000,0,100,8192,0\n"
            f"{model},27,7000,16000,0,5100,8192,75\n"
            f"{model},25,6500,16000,0,5200,8192,70\n",
            encoding="utf-8",
        )
        metrics = {"fd_precision": 0.75, "fd_recall": 0.9, "inferred_3nf": True, "gold_3nf": True,
                   "schema_success": True, "full_agent_success": coder == "ok"}
        postgres = "passed" if status == "ok" else "not_run"
        row = {"case_id": "reference", "model": model, "mode": "multi", "status": status, "seconds": seconds,
               "postgres_status": postgres, "coder_status": coder, **options, **metrics}
        with (benchmark / "summary.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=row.keys())
            writer.writeheader()
            writer.writerow(row)
        design = {"run": {"model": model, "mode": "multi", "provider": "ollama", "status": status,
                          "seconds": seconds, "requirements": requirements, "error": error,
                          "trace": [{"agent": "analyst", "usage": {"done_reason": "stop"}}],
                          "ollama_options": options, "artifact": {"coder_status": coder}},
                  "metrics": metrics, "postgres": {"status": postgres}}
        path = benchmark / "reference_multi.json"
        if limits is not None:
            design["run"]["ollama_limits"] = limits
        path.write_text(json.dumps(design), encoding="utf-8")
        return path

    def test_specific_error_codes_distinguish_failures_with_same_length_metadata(self):
        trace = [{"agent": "single", "status": "error", "usage": {
            "done_reason": "length", "eval_count": 1536, "response_chars": 100,
        }}]
        options = {"num_predict": 1536}
        for code, kind in (("ollama_output_limit", "num_predict_truncated"),
                           ("ollama_context_limit", "context_limit"),
                           ("ollama_json_invalid", "invalid_json"),
                           ("ollama_json_incomplete", "incomplete_json"),
                           ("ollama_schema_mismatch", "schema_mismatch"),
                           ("ollama_degenerate_output", "degenerate_output"),
                           ("ollama_array_limit", "output_array_limit"),
                           ("attributes_duplicate", "duplicate_attributes"),
                           ("ollama_design_token_limit", "design_token_limit")):
            with self.subTest(code=code):
                self.assertEqual(failure_diagnostics("error", "not_run", False, trace, "", options, code)["failure_kind"], kind)
        self.assertEqual(failure_diagnostics("error", "not_run", False, trace, "", options)["failure_kind"],
                         "num_predict_truncated")

    def test_structural_limit_has_its_own_failure_kind_and_agent(self):
        trace = [{"agent": "analyst", "status": "rejected", "error_code": "case_attribute_limit",
                  "usage": {"done_reason": "stop", "eval_count": 1791}},
                 {"agent": "auditor", "error_code": "case_attribute_limit"}]
        summary = failure_diagnostics("error", "not_run", False, trace, "", {}, "case_attribute_limit")
        self.assertEqual((summary["failure_kind"], summary["failed_agent"], summary["failed_output_tokens"]),
                         ("case_attribute_limit", "analyst", 1791))

    def test_timing_success_timeout_quality_and_resource_peaks(self):
        self.measurement("a", seconds=10)
        self.measurement("b", seconds=20)
        self.measurement("c", seconds=30, coder="fallback")
        self.measurement("d", seconds=300, status="error", error="Ollama superó el límite de 300.0 s por consulta")
        rows, issues = collect(self.root)
        self.assertEqual(issues, [])
        group, = aggregate(rows)
        self.assertEqual((group["attempts"], group["completed_count"], group["timeout_count"]), (4, 3, 1))
        self.assertEqual(group["success_rate"], 0.5)
        self.assertEqual(group["coder_fallback_count"], 1)
        self.assertEqual(group["postgres_passed_count"], 3)
        self.assertEqual(group["completed_seconds_median"], 20)
        self.assertEqual(group["completed_seconds_mean"], 20)
        self.assertEqual(group["completed_seconds_stdev"], 10)
        self.assertEqual((group["completed_seconds_min"], group["completed_seconds_max"]), (10, 30))
        self.assertEqual(group["attempt_seconds_max"], 300)
        self.assertEqual((group["fd_precision_mean"], group["fd_recall_mean"], group["inferred_3nf_mean"]), (0.75, 0.9, 1))
        self.assertEqual([group[f"peak_{key}"] for key in
                          ("cpu_percent", "ram_used_mib", "vram_used_mib", "gpu_percent")],
                         [27, 7000, 5200, 75])
        report(self.output, rows, issues, plots=False)
        self.assertTrue((self.output / "grupos.csv").exists())
        self.assertTrue((self.output / "configuraciones.csv").exists())
        with (self.output / "criterios_exito.csv").open(newline="") as stream:
            by_run = list(csv.DictReader(stream))
        self.assertEqual(by_run[0]["generation_success"], "True")
        self.assertEqual(by_run[0]["ddl_success"], "True")
        self.assertEqual(by_run[0]["integral_success"], "False")
        self.assertEqual(by_run[-1]["ddl_success"], "False")

    def test_configurations_and_unverified_experiments_never_share_groups(self):
        self.measurement("standard")
        self.measurement("raw", profile="raw-prefill")
        self.measurement("cold", thermal="cold")
        self.measurement("short", timeout=120)
        self.measurement("another-digest", digest="otro")
        self.measurement("another-prompt", requirements="Caso revisado")
        self.measurement("unverified-a", thermal=None)
        self.measurement("unverified-b", thermal=None)
        self.measurement("guarded", limits={"stream_guard": True})
        self.measurement("unguarded", limits={"stream_guard": False})
        groups = aggregate(collect(self.root)[0])
        self.assertEqual(len(groups), 10)
        self.assertEqual(sum(row["thermal"] == "unknown" for row in groups), 2)
        self.assertEqual(sum(row["profile"] == "raw-prefill" for row in groups), 1)
        self.assertTrue(all(row["completed_seconds_stdev"] is None for row in groups))

    def test_raw_selection_fences_preliminary_runs_and_provenance_changes(self):
        rows = []
        for name, profile, series in (("a", "raw-prefill", "old"), ("b", "standard", "old"),
                                      ("c", "raw-prefill", "old"), ("d", "raw-prefill", "new")):
            options = MATRIX_OPTIONS if profile == "standard" else {**MATRIX_OPTIONS, "deepseek_profile": profile}
            rows.append({
                "model": "deepseek-r1:8b", "profile": profile, "case_id": "pedidos_tienda",
                "mode": "multi", "thermal": "cold", "measurement": f"deepseek/{name}",
                "result_json": name, "series_id": series, "config_id": f"{profile}-{series}", "case_sha256": "case",
                "configuration": json.dumps({"options": options}), "setup_verified": True, "monitor_issue": "",
            })
        selected, excluded, pending = select_matrix(rows, "b", None, 3, profile="raw-prefill")
        self.assertEqual([item["result_json"] for item in selected], ["c"])
        self.assertEqual(len(pending), 12)
        self.assertEqual(sum(item["pending"] for item in pending), 35)
        self.assertIn("procedencia", next(item for item in excluded if item["result_json"] == "d")["reason"])
        selected, _, pending = select_matrix(rows, "b", "d", 3)
        self.assertEqual([item["result_json"] for item in selected], ["b"])
        self.assertEqual(len(pending), 36)

    def test_source_and_prompt_digests_are_used_for_grouping(self):
        for key, mark in (("before", "1"), ("after", "2")):
            path = self.measurement(key)
            data = json.loads(path.read_text())
            provenance = {"git_commit": "commit", "code_sha256": mark * 64, "prompts_sha256": mark * 64,
                          "cases_sha256": "3" * 64}
            data["provenance"] = provenance
            path.write_text(json.dumps(data))
            (path.parent / "provenance.json").write_text(json.dumps(provenance))
        rows, issues = collect(self.root)
        self.assertEqual(issues, [])
        self.assertEqual(len(aggregate(rows)), 2)
        self.assertEqual({row["prompts_sha256"] for row in rows}, {"1" * 64, "2" * 64})
        path = next(self.root.rglob("provenance.json"))
        data = json.loads(path.read_text())
        path.write_text(json.dumps({**data, "prompts_sha256": "a" * 64}))
        rows, issues = collect(self.root)
        self.assertEqual(len(rows), 1)
        self.assertIn("procedencia", issues[0]["detail"])

    def test_skips_unfinished_and_inconsistent_artifacts(self):
        first = self.measurement("not-finished")
        (first.parent / "summary.csv").unlink()
        second = self.measurement("inconsistent")
        data = json.loads(second.read_text(encoding="utf-8"))
        data["run"]["ollama_options"]["num_ctx"] = 8192
        second.write_text(json.dumps(data), encoding="utf-8")
        final = self.measurement("complete")
        before = final.read_bytes()
        rows, issues = collect(self.root)
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(issues), 2)
        self.assertEqual(final.read_bytes(), before)

    def test_resource_samples_of_a_batch_are_attributed_to_the_correct_window(self):
        events = [
            {"timestamp_utc": "2026-11-26T00:00:00+00:00", "gpu_percent": "95"},
            {"timestamp_utc": "2026-11-26T00:00:05+00:00", "gpu_percent": "45"},
            {"timestamp_utc": "2026-11-26T00:00:09+00:00", "gpu_percent": "100"},
        ]
        run = {"started_at": "2026-11-26T00:00:04+00:00"}
        self.assertEqual(case_samples(events, run, False, 5), ([events[1]], "design_window"))

    @unittest.skipUnless(find_spec("matplotlib"), "Instala el extra analysis para comprobar las figuras")
    def test_report_generates_pdf_and_svg_with_failed_runs(self):
        self.measurement("success")
        self.measurement("timeout", status="error", seconds=300, error="timed out")
        rows, issues = collect(self.root)
        report(self.output, rows, issues, plots=True)
        pdfs, svgs = list(self.output.glob("*.pdf")), list(self.output.glob("*.svg"))
        self.assertEqual((len(pdfs), len(svgs)), (2, 2))
        self.assertTrue(all(path.read_bytes().startswith(b"%PDF") for path in pdfs))
        self.assertTrue(all("<svg" in path.read_text(encoding="utf-8") for path in svgs))
