from __future__ import annotations

import json
from pathlib import Path

import duckdb

from conftest import make_workspace_path
from pricing_foundation.seed.evaluate import evaluate_dataset_directory
from pricing_foundation.seed.generate import GenerationConfig, generate_candidate_dataset
from pricing_foundation.seed.io import export_dataset_to_csv, load_seed_directory
from pricing_foundation.seed.pipeline import approve_candidate_seed, generate_candidate_seed


def test_generator_is_deterministic() -> None:
    config = GenerationConfig(seed=20260414, account_count=60)
    first = generate_candidate_dataset(config)
    second = generate_candidate_dataset(config)

    assert first.manifest == second.manifest
    assert first.tables == second.tables


def test_candidate_dataset_passes_realism_evaluation() -> None:
    workspace = make_workspace_path("seed_eval")
    candidate_dir = workspace / "candidate"

    dataset = generate_candidate_dataset(GenerationConfig(seed=20260414, account_count=180))
    export_dataset_to_csv(dataset.tables, candidate_dir, manifest=dataset.manifest)

    report = evaluate_dataset_directory(candidate_dir)
    assert report.status == "pass"
    assert report.summary["critical_passed"] is True


def test_approval_is_blocked_for_tampered_candidate() -> None:
    workspace = make_workspace_path("seed_reject")
    candidate_dir = workspace / "candidate"
    seed_dir = workspace / "seed"
    reports_dir = workspace / "reports"

    dataset = generate_candidate_dataset(GenerationConfig(seed=20260414, account_count=120))
    export_dataset_to_csv(dataset.tables, candidate_dir, manifest=dataset.manifest)

    accounts_csv = candidate_dir / "accounts.csv"
    lines = accounts_csv.read_text(encoding="utf-8").splitlines()
    accounts_csv.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")

    report, approved = approve_candidate_seed(candidate_dir, seed_dir, reports_dir)
    assert approved is False
    assert report.status == "fail"
    assert not seed_dir.exists() or not any(seed_dir.glob("*.csv"))


def test_canonical_seed_can_be_loaded_after_approval() -> None:
    workspace = make_workspace_path("seed_load")
    candidate_dir = workspace / "candidate"
    seed_dir = workspace / "seed"
    reports_dir = workspace / "reports"
    db_path = workspace / "loaded.duckdb"

    generate_candidate_seed(candidate_dir, GenerationConfig(seed=20260414, account_count=180))
    report, approved = approve_candidate_seed(candidate_dir, seed_dir, reports_dir)

    assert approved is True
    assert report.status == "pass"
    assert (seed_dir / "manifest.json").exists()
    assert (seed_dir / "approval_manifest.json").exists()

    approval_manifest = json.loads((seed_dir / "approval_manifest.json").read_text(encoding="utf-8"))
    assert approval_manifest["approved_status"] == "pass"

    connection = duckdb.connect(str(db_path))
    try:
        counts = load_seed_directory(connection, seed_dir)
    finally:
        connection.close()

    assert counts["accounts"] == 180
    assert counts["opportunities"] > 0
