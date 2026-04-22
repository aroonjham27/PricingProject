from __future__ import annotations

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pricing_foundation.seed.generate import GenerationConfig
from pricing_foundation.seed.pipeline import approve_candidate_seed, generate_candidate_seed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate, evaluate, and approve the canonical seed dataset.")
    parser.add_argument("--seed", type=int, default=GenerationConfig().seed)
    parser.add_argument("--account-count", type=int, default=GenerationConfig().account_count)
    parser.add_argument("--candidate-dir", type=Path, default=PROJECT_ROOT / "data" / "candidate")
    parser.add_argument("--seed-dir", type=Path, default=PROJECT_ROOT / "data" / "seed")
    parser.add_argument("--reports-dir", type=Path, default=PROJECT_ROOT / "data" / "reports")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    generate_candidate_seed(
        args.candidate_dir,
        GenerationConfig(seed=args.seed, account_count=args.account_count),
    )
    report, approved = approve_candidate_seed(args.candidate_dir, args.seed_dir, args.reports_dir)
    print(f"Evaluation status: {report.status}")
    if approved:
        print(f"Canonical seed exported to: {args.seed_dir}")
        return 0
    print("Canonical export blocked because the candidate dataset did not pass evaluation.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

