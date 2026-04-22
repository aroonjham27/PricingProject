from __future__ import annotations

import argparse
from pathlib import Path
import sys

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pricing_foundation.schema import EXPECTED_TABLES, SCHEMA_NAME, default_database_path, initialize_schema


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Initialize the DuckDB schema for the pricing foundation.")
    parser.add_argument(
        "--db-path",
        type=Path,
        default=default_database_path(PROJECT_ROOT),
        help="Path to the DuckDB database file to initialize.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    db_path = args.db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)

    connection = duckdb.connect(str(db_path))
    try:
        initialize_schema(connection)
    finally:
        connection.close()

    print(f"Initialized DuckDB schema at: {db_path}")
    print(f"Schema: {SCHEMA_NAME}")
    print("Tables:")
    for table_name in EXPECTED_TABLES:
        print(f" - {SCHEMA_NAME}.{table_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
