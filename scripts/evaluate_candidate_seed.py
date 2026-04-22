from __future__ import annotations

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pricing_foundation.seed.evaluate import evaluate_dataset_directory, write_evaluation_outputs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate the candidate synthetic dataset.")
    parser.add_argument("--input-dir", type=Path, default=PROJECT_ROOT / "data" / "candidate")
    parser.add_argument("--reports-dir", type=Path, default=PROJECT_ROOT / "data" / "reports")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = evaluate_dataset_directory(args.input_dir)
    json_path, markdown_path = write_evaluation_outputs(report, args.reports_dir)
    print(f"Evaluation status: {report.status}")
    print(f"JSON report: {json_path}")
    print(f"Markdown report: {markdown_path}")
    return 0 if report.status == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())

