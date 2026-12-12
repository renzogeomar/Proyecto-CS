import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "revision"))

from campaign_report import paired_seed_outcomes, quality  # noqa: E402
from corpus import reference  # noqa: E402
from experimental import schedule  # noqa: E402
from external_sample import sample_corpus  # noqa: E402
from schemaagent_campaign import score  # noqa: E402
from summarize import summarise  # noqa: E402

from modelador.revision_metrics import compare_fds, compare_fks, compare_relations  # noqa: E402


def schema_case(case_id, authority, size=3):
    return {
        "id": case_id,
        "corpus": "rschema",
        "has_published_ddl": True,
        "requirements": {"en": "Requisito " + case_id},
        "expected": {
            "fd_authority": authority,
            "attributes": [f"a{index}" for index in range(size)],
            "functional_dependencies": [],
            "foreign_keys": [],
            "foreign_keys_complete": True,
            "tables": [{"name": "t", "columns": [f"a{index}" for index in range(size)],
                        "primary_key": ["a0"]}],
        },
    }


def test_reference_projects_keys_and_flags_ambiguous_columns():
    good = reference({"table": {"Attributes": ["id", "name"], "Primary key": ["id"], "Foreign key": {}}})
    assert good["fd_authority"] == "keys_projected"
    assert good["functional_dependencies"] == [{"determinant": ["id"], "dependent": ["name"]}]

    repeated = reference({
        "one": {"Attributes": ["id", "code"], "Primary key": ["id"], "Foreign key": {}},
        "two": {"Attributes": ["id"], "Primary key": ["id"], "Foreign key": {}},
    })
    assert repeated["fd_authority"] == "unscored"
    assert repeated["repeated_column_names"] == ["id"]


def test_reference_rejects_foreign_keys_without_verifiable_target():
    parsed = reference({
        "parent": {"Attributes": ["id"], "Primary key": ["id"], "Foreign key": {}},
        "child": {"Attributes": ["id", "parent_id"], "Primary key": ["id"],
                  "Foreign key": {"parent_id": {"missing": ["id"]}}},
    })
    assert parsed["foreign_keys_complete"] is False
    assert parsed["foreign_keys"] == []
    assert parsed["reference_issues"]


def test_external_sample_is_balanced_and_deterministic():
    cases = [schema_case(f"k{index}", "keys_projected") for index in range(6)]
    cases += [schema_case(f"u{index}", "unscored") for index in range(6)]
    corpus = {"cases": cases}
    first = sample_corpus(corpus)
    second = sample_corpus(corpus)
    assert first == second
    assert len(first["cases"]) == 6
    authorities = [case["expected"]["fd_authority"] for case in first["cases"]]
    assert authorities.count("keys_projected") == 3
    assert authorities.count("unscored") == 3
    assert first["selection"]["seed"] == 42


def test_schedule_counts_quality_latency_and_seed_matrix():
    cases = [{"id": "c1", "requirements": {"es": "x"}}]
    quality_tasks = list(schedule(cases, ["qwen4b"], ["single"], "quality"))
    assert len(quality_tasks) == 6
    assert {(task["seed"], task["temperature"]) for task in quality_tasks} == {
        (42, 0), (11, 0.3), (23, 0.3), (42, 0.3), (67, 0.3), (101, 0.3)
    }
    latency_tasks = list(schedule(cases, ["qwen4b"], ["single"], "latency"))
    assert len(latency_tasks) == 6
    assert {(task["pair"], task["load"]) for task in latency_tasks} == {
        (1, "cold"), (1, "warm"), (2, "cold"), (2, "warm"), (3, "cold"), (3, "warm")
    }
    assert all(task["seed"] == 42 and task["temperature"] == 0 for task in latency_tasks)
    both = list(schedule(cases, ["qwen4b"], ["single"], "both"))
    assert len(both) == 12


def test_summarize_quality_denominator_and_latency_pairs(tmp_path):
    cold = {"configuration": "qwen4b", "method": "single", "language": "es", "case": "c1",
            "load": "cold", "seed": 42, "temperature": 0, "pair": 1}
    warm = {**cold, "load": "warm"}
    quality_task = {**cold, "load": "quality", "pair": None}
    manifest = {"tasks": [quality_task, cold, warm]}
    (tmp_path / "runs").mkdir()
    records = [
        {"task": quality_task, "run": {"status": "ok", "seconds": 20.0},
         "metrics": {"integral_v2_applicable": True, "integral_v2": True},
         "usage": {}, "postgres": {"seconds": 1.0}},
        {"task": cold, "run": {"status": "ok", "seconds": 10.0},
         "metrics": {"integral_v2_applicable": True, "integral_v2": True},
         "usage": {}, "postgres": {"seconds": 1.0}},
        {"task": warm, "run": {"status": "ok", "seconds": 15.0},
         "metrics": {"integral_v2_applicable": True, "integral_v2": True},
         "usage": {}, "postgres": {"seconds": 1.0}},
    ]
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    for index, record in enumerate(records, 1):
        (tmp_path / "runs" / f"{index:07d}.json").write_text(json.dumps(record))

    summary = summarise(tmp_path)
    assert summary["planned"] == 3
    assert summary["recorded"] == 3
    assert summary["quality"][0]["integral_passed"] == 1
    assert summary["quality"][0]["integral_denominator"] == 1
    pair = summary["latency_pairs"][0]
    assert pair["paired_runs"] == 1
    assert pair["warm_minus_cold"]["design_seconds"]["median"] == 5.0


def test_campaign_report_quality_and_seed_pairs():
    rows = [
        {"task": {"configuration": "qwen4b", "case": "c1", "method": "single", "seed": 11, "load": "quality"},
         "run": {"status": "ok", "error_code": None},
         "postgres": {"status": "passed"},
         "metrics": {"integral_v2": True, "integral_v2_applicable": True,
                     "functional_dependencies": {"equivalent": True, "literal": {"precision": 1.0, "recall": 1.0, "f1": 1.0}},
                     "foreign_keys": {"precision": 1.0, "recall": 1.0, "f1": 1.0},
                     "relations": {"f1": 1.0}}},
        {"task": {"configuration": "qwen4b", "case": "c1", "method": "single", "seed": 23, "load": "quality"},
         "run": {"status": "ok", "error_code": None},
         "postgres": {"status": "passed"},
         "metrics": {"integral_v2": False, "integral_v2_applicable": True,
                     "functional_dependencies": None, "foreign_keys": None, "relations": None}},
    ]
    summary = quality(rows)
    assert summary["runs"] == 2
    assert summary["ddl_passed"] == 2
    assert summary["integral_passed"] == 1
    pairs = paired_seed_outcomes(rows)
    assert pairs == {"pairs": 1, "different": 1}


def test_revision_metrics_empty_and_unscored_cases():
    assert compare_fds([], [], ["a"])["equivalent"] is True
    assert compare_relations([], {"tables": None}) is None
    assert compare_fks([], [], {"foreign_keys": [], "foreign_keys_complete": False}) is None


def test_schemaagent_score_rejects_invalid_and_scores_valid_schema():
    expected = {
        "tables": [{"name": "t", "columns": ["id"], "primary_key": ["id"]}],
        "foreign_keys": [], "foreign_keys_complete": True,
        "attributes": ["id"], "functional_dependencies": [],
    }
    assert score(None, expected)["status"] == "invalid_schema"
    assert score({"t": {"Attributes": "id"}}, expected)["status"] == "invalid_schema"
    result = score({"t": {"Attributes": ["id"], "Primary key": ["id"]}}, expected)
    assert result["status"] == "schema_returned"
    assert result["relations"]["f1"] == 1.0
    assert result["foreign_keys"]["f1"] == 1.0


def fake_revision_tree(root):
    revision = root / "revision"
    campaign = revision / "campana-test"
    (campaign / "runs").mkdir(parents=True)
    task = {"configuration": "qwen4b", "case": "c1", "language": "es", "method": "single",
            "seed": 42, "temperature": 0, "load": "quality", "pair": None}
    manifest = {"tasks": [task], "provenance": {"ollama_version": "0.40.22"}}
    (campaign / "manifest.json").write_text(json.dumps(manifest))
    record = {
        "task": task, "preparation": {"model_digest": "abc"},
        "run": {"status": "ok", "seconds": 1.0, "model": "qwen3.5:4b", "trace": [{"agent": "single", "status": "ok"}]},
        "postgres": {"status": "passed", "seconds": 0.1, "detail": "ok"},
        "resources": [{"monotonic": 1.0, "cpu_percent": 10.0, "rss_bytes": 1048576, "gpu_mib": 100,
                       "other_gpu_mib_by_pid": {}},
                      {"monotonic": 2.0, "cpu_percent": 20.0, "rss_bytes": 2097152, "gpu_mib": 200,
                       "other_gpu_mib_by_pid": {}}],
        "usage": {"input_tokens": 10, "output_tokens": 20, "generation_seconds": 0.5},
        "metrics": {"integral_v2": True, "integral_v2_applicable": True,
                    "functional_dependencies": {"equivalent": True, "literal": {"precision": 1.0, "recall": 1.0, "f1": 1.0}},
                    "foreign_keys": {"precision": 1.0, "recall": 1.0, "f1": 1.0},
                    "relations": {"f1": 1.0}, "attributes": {"precision": 1.0, "recall": 1.0}},
    }
    (campaign / "runs" / "0000001.json").write_text(json.dumps(record))
    (revision / "corpus.json").write_text(json.dumps({"cases": []}))
    for blocked in ("models", ".venv", "postgres", "upstream"):
        directory = revision / blocked
        directory.mkdir(exist_ok=True)
        (directory / "hidden.bin").write_bytes(b"no debe entrar")
    repo = root / "repo"
    (repo / "paper-cinco-modelos" / "generated").mkdir(parents=True)
    (repo / "paper-cinco-modelos" / "generated" / "tabla.tex").write_text("tabla")
    (repo / "paper" / "evidencias").mkdir(parents=True)
    return revision, repo


def test_package_evidence_excludes_models_and_verifies(tmp_path):
    revision, repo = fake_revision_tree(tmp_path)
    output = tmp_path / "salida.zip"
    command = [
        sys.executable, str(ROOT / "scripts" / "revision" / "package_evidence.py"),
        "--revision-dir", str(revision), "--repo-root", str(repo),
        "--output", str(output), "--no-benchmark",
    ]
    subprocess.run(command, check=True, capture_output=True, text=True)
    with zipfile.ZipFile(output) as bundle:
        names = set(bundle.namelist())
    assert "campanas/campana-test/manifest.json" in names
    assert "campanas/campana-test/runs/0000001.json" in names
    assert "trazas/campana-test/0000001.json" in names
    assert "consolidados/runs.csv" in names
    assert "MANIFEST.json" in names
    assert not any(name.startswith(("models/", ".venv/", "postgres/", "upstream/")) for name in names)
    verify = [sys.executable, str(ROOT / "scripts" / "revision" / "package_evidence.py"),
              "--verify", str(output)]
    subprocess.run(verify, check=True, capture_output=True, text=True)


def test_package_evidence_rejects_secret(tmp_path):
    revision, repo = fake_revision_tree(tmp_path)
    (repo / "paper-cinco-modelos" / "generated" / "fuga.txt").write_text("sk-" + "a" * 32)
    output = tmp_path / "salida.zip"
    command = [
        sys.executable, str(ROOT / "scripts" / "revision" / "package_evidence.py"),
        "--revision-dir", str(revision), "--repo-root", str(repo),
        "--output", str(output), "--no-benchmark",
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode != 0
    assert "secreto" in result.stderr.lower()

def test_full_protocol_totals_match_published_plan():
    """Fija el tamaño de la campaña: 90 del piloto, 60 de semillas, 60 externos."""
    from experimental import CONFIGS, SEEDS

    cases = [
        {"id": name, "requirements": {"es": "x"}}
        for name in ("matricula_universitaria", "pedidos_tienda", "citas_clinica")
    ]
    configurations = list(CONFIGS)
    assert len(configurations) == 5
    quality_seeds = [seed for seed, temperature in SEEDS if temperature > 0]
    assert quality_seeds == [11, 23, 42, 67, 101]

    pilot = list(schedule(cases, configurations, ("single", "multi"), "both", SEEDS))
    pilot = [task for task in pilot if task["temperature"] == 0 and task["pair"] in (None, 1)]
    assert len(pilot) == 90
    for configuration in configurations:
        assert sum(task["configuration"] == configuration for task in pilot) == 18

    seeds = list(schedule(cases, configurations, ("single", "multi"), "quality",
                          [(seed, 0.3) for seed in (11, 23)]))
    assert len(seeds) == 60
    assert {task["seed"] for task in seeds} == {11, 23}

    external = [{"id": f"e{index}", "requirements": {"en": "x"}} for index in range(6)]
    external_quality = list(schedule(external, configurations, ("single", "multi"), "quality",
                                     [(42, 0)]))
    assert len(external_quality) == 60

    budget = [{"id": name, "requirements": {"es": "x"}} for name in ("pedidos_tienda", "citas_clinica")]
    llama = list(schedule(budget, ["llama31-8b"], ("single",), "quality", [(42, 0)]))
    assert len(llama) == 2


def test_compare_cuts_reports_changed_macros(tmp_path):
    baseline = tmp_path / "base"
    current = tmp_path / "new"
    baseline.mkdir()
    current.mkdir()
    (baseline / "conteo.tex").write_text("\\newcommand{\\RunCount}{90}\n\\newcommand{\\QualityCount}{30}\n")
    (current / "conteo.tex").write_text("\\newcommand{\\RunCount}{88}\n\\newcommand{\\QualityCount}{30}\n")
    (baseline / "resumen.json").write_text(json.dumps({
        "qwen4b": {"runs": 18, "quality_runs": 6, "quality_integral": 6, "ddl_passed": 18}
    }))
    (current / "resumen.json").write_text(json.dumps({
        "qwen4b": {"runs": 18, "quality_runs": 6, "quality_integral": 5, "ddl_passed": 17}
    }))
    output = tmp_path / "informe.md"
    command = [
        sys.executable, str(ROOT / "scripts" / "revision" / "compare_cuts.py"),
        "--baseline", str(baseline), "--current", str(current), "--output", str(output),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    assert "RunCount" in result.stdout
    text = output.read_text()
    assert "| `\\RunCount` |" in text
    assert "**cambia**" in text
    assert "90" in text and "88" in text


def test_progress_reports_registered_runs(tmp_path, monkeypatch):
    import progress

    campaign = tmp_path / ".revision" / "preliminar-gpu-libre-20261206"
    (campaign / "runs").mkdir(parents=True)
    task = {"configuration": "qwen4b", "case": "c1", "method": "single", "load": "quality"}
    (campaign / "runs" / "0000001.json").write_text(json.dumps({
        "task": task, "run": {"status": "ok", "seconds": 10.0}, "postgres": {"status": "passed"},
        "metrics": {"integral_v2": True},
    }))
    monkeypatch.setattr(progress, "ROOT", tmp_path)
    summary = progress.summary(campaign, 36)
    assert summary["recorded"] == 1
    assert summary["integral"] == 1
    assert summary["postgres"] == 1
    assert summary["design_seconds"] == 10.0
