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
from pricing_foundation.semantic import REQUIRED_VIEWS, SEMANTIC_SCHEMA_NAME, initialize_semantic_views


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Load the approved canonical seed dataset into DuckDB.")
    parser.add_argument("--input-dir", type=Path, default=PROJECT_ROOT / "data" / "seed")
    parser.add_argument("--db-path", type=Path, default=PROJECT_ROOT / "data" / "pricing_foundation.duckdb")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.input_dir.exists():
        raise FileNotFoundError(f"Canonical seed directory not found: {args.input_dir}")
    args.db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = duckdb.connect(str(args.db_path))
    try:
        counts = load_seed_directory(connection, args.input_dir)
        initialize_semantic_views(connection)
    finally:
        connection.close()

    print(f"Loaded canonical seed into: {args.db_path}")
    for table_name, row_count in counts.items():
        print(f" - {table_name}: {row_count}")
    print("Applied governed semantic views:")
    for view_name in REQUIRED_VIEWS:
        print(f" - {SEMANTIC_SCHEMA_NAME}.{view_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
