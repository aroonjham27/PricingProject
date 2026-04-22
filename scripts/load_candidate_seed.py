from __future__ import annotations

import argparse
from pathlib import Path
import sys

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pricing_foundation.seed.io import load_seed_directory


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Load the candidate seed dataset into DuckDB.")
    parser.add_argument("--input-dir", type=Path, default=PROJECT_ROOT / "data" / "candidate")
    parser.add_argument("--db-path", type=Path, default=PROJECT_ROOT / "data" / "candidate.duckdb")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    args.db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(args.db_path))
    try:
        counts = load_seed_directory(connection, args.input_dir)
    finally:
        connection.close()

    print(f"Loaded candidate dataset into: {args.db_path}")
    for table_name, row_count in counts.items():
        print(f" - {table_name}: {row_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

