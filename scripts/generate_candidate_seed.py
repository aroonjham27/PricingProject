from __future__ import annotations

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pricing_foundation.seed.generate import GenerationConfig
from pricing_foundation.seed.pipeline import generate_candidate_seed


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate the deterministic candidate synthetic dataset.")
    parser.add_argument("--seed", type=int, default=GenerationConfig().seed)
    parser.add_argument("--account-count", type=int, default=GenerationConfig().account_count)
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ROOT / "data" / "candidate")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    counts = generate_candidate_seed(
        args.output_dir,
        GenerationConfig(seed=args.seed, account_count=args.account_count),
    )
    print(f"Candidate dataset generated at: {args.output_dir}")
    for table_name, row_count in counts.items():
        print(f" - {table_name}: {row_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

