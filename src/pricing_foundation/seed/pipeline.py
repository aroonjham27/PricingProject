from __future__ import annotations

from pathlib import Path
import json

from .evaluate import EvaluationReport, evaluate_dataset_directory, write_evaluation_outputs
from .generate import GenerationConfig, generate_candidate_dataset
from .io import export_dataset_to_csv, replace_directory_contents

PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _to_repo_relative(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(PROJECT_ROOT.resolve()))
    except ValueError:
        return str(path)


def generate_candidate_seed(candidate_dir: Path, config: GenerationConfig | None = None) -> dict[str, int]:
    dataset = generate_candidate_dataset(config)
    return export_dataset_to_csv(dataset.tables, candidate_dir, manifest=dataset.manifest)


def approve_candidate_seed(
    candidate_dir: Path,
    seed_dir: Path,
    reports_dir: Path,
) -> tuple[EvaluationReport, bool]:
    report = evaluate_dataset_directory(candidate_dir)
    report_json, report_md = write_evaluation_outputs(report, reports_dir)
    if report.status == "pass":
        replace_directory_contents(candidate_dir, seed_dir, include_manifest=True)
        portable_summary = dict(report.summary)
        if portable_summary.get("dataset_dir"):
            portable_summary["dataset_dir"] = _to_repo_relative(Path(portable_summary["dataset_dir"]))
        approval_manifest = {
            "approved_status": report.status,
            "evaluation_report_json": _to_repo_relative(report_json),
            "evaluation_report_markdown": _to_repo_relative(report_md),
            "summary": portable_summary,
        }
        (seed_dir / "approval_manifest.json").write_text(
            json.dumps(approval_manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return report, True
    return report, False
