from __future__ import annotations

import argparse
from pathlib import Path
import sys

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pricing_foundation.semantic import REQUIRED_VIEWS, SEMANTIC_SCHEMA_NAME, initialize_semantic_views


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Apply governed semantic views to a DuckDB database.")
    parser.add_argument("--db-path", type=Path, default=PROJECT_ROOT / "data" / "pricing_foundation.duckdb")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    connection = duckdb.connect(str(args.db_path))
    try:
        initialize_semantic_views(connection)
    finally:
        connection.close()

    print(f"Applied semantic views to: {args.db_path}")
    for view_name in REQUIRED_VIEWS:
        print(f" - {SEMANTIC_SCHEMA_NAME}.{view_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
