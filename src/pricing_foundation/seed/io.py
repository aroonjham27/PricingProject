from __future__ import annotations

import csv
import json
import shutil
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from pricing_foundation.schema import SCHEMA_NAME, initialize_schema

CANDIDATE_DIR_NAME = "candidate"
SEED_DIR_NAME = "seed"
REPORTS_DIR_NAME = "reports"

SEED_TABLE_ORDER = (
    "accounts",
    "products",
    "opportunities",
    "opportunity_line_items",
    "competitors",
    "opportunity_competitors",
    "price_snapshots",
    "contracts",
    "contract_terms",
    "win_loss_details",
    "usage_metrics",
)


def serialize_value(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    return value


def export_dataset_to_csv(
    dataset: dict[str, list[dict[str, Any]]],
    output_dir: Path,
    manifest: dict[str, Any] | None = None,
) -> dict[str, int]:
    output_dir.mkdir(parents=True, exist_ok=True)
    row_counts: dict[str, int] = {}

    for table_name in SEED_TABLE_ORDER:
        rows = dataset.get(table_name)
        if rows is None:
            raise KeyError(f"Dataset is missing required table: {table_name}")
        if not rows:
            raise ValueError(f"Dataset table has no rows and cannot be exported: {table_name}")

        csv_path = output_dir / f"{table_name}.csv"
        fieldnames = list(rows[0].keys())
        with csv_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow({key: serialize_value(value) for key, value in row.items()})
        row_counts[table_name] = len(rows)

    manifest_payload = dict(manifest or {})
    manifest_payload["row_counts"] = row_counts
    with (output_dir / "manifest.json").open("w", encoding="utf-8") as handle:
        json.dump(manifest_payload, handle, indent=2, sort_keys=True)
        handle.write("\n")

    return row_counts


def reset_loaded_tables(connection) -> None:
    for table_name in reversed(SEED_TABLE_ORDER):
        connection.execute(f"DELETE FROM {SCHEMA_NAME}.{table_name}")


def load_seed_directory(connection, dataset_dir: Path, reset_existing: bool = True) -> dict[str, int]:
    dataset_dir = dataset_dir.resolve()

    if reset_existing:
        connection.execute(f"DROP SCHEMA IF EXISTS {SCHEMA_NAME} CASCADE")

    initialize_schema(connection)

    row_counts: dict[str, int] = {}
    for table_name in SEED_TABLE_ORDER:
        csv_path = dataset_dir / f"{table_name}.csv"
        if not csv_path.exists():
            raise FileNotFoundError(f"Missing dataset file: {csv_path}")
        if table_name == "accounts":
            connection.execute(
                f"""
                CREATE OR REPLACE TEMP TABLE staged_accounts AS
                SELECT *
                FROM read_csv_auto('{csv_path.as_posix()}', header = true)
                """
            )
            connection.execute(
                f"""
                INSERT INTO {SCHEMA_NAME}.accounts (
                    account_id,
                    account_external_id,
                    account_name,
                    parent_account_id,
                    segment,
                    industry,
                    sales_region,
                    country_code,
                    employee_band,
                    annual_revenue_band,
                    customer_status
                )
                SELECT
                    account_id,
                    account_external_id,
                    account_name,
                    NULL AS parent_account_id,
                    segment,
                    industry,
                    sales_region,
                    country_code,
                    employee_band,
                    annual_revenue_band,
                    customer_status
                FROM staged_accounts
                """
            )
            connection.execute(
                f"""
                UPDATE {SCHEMA_NAME}.accounts AS target
                SET parent_account_id = staged.parent_account_id
                FROM staged_accounts AS staged
                WHERE target.account_id = staged.account_id
                  AND staged.parent_account_id IS NOT NULL
                """
            )
            connection.execute("DROP TABLE staged_accounts")
        else:
            connection.execute(
                f"""
                INSERT INTO {SCHEMA_NAME}.{table_name} BY NAME
                SELECT *
                FROM read_csv_auto('{csv_path.as_posix()}', header = true)
                """
            )
        row_counts[table_name] = connection.execute(
            f"SELECT COUNT(*) FROM {SCHEMA_NAME}.{table_name}"
        ).fetchone()[0]
    return row_counts


def replace_directory_contents(source_dir: Path, target_dir: Path, include_manifest: bool = True) -> None:
    target_dir.mkdir(parents=True, exist_ok=True)

    for existing in target_dir.glob("*"):
        if existing.is_file():
            existing.unlink()
        elif existing.is_dir():
            shutil.rmtree(existing)

    for table_name in SEED_TABLE_ORDER:
        shutil.copy2(source_dir / f"{table_name}.csv", target_dir / f"{table_name}.csv")

    if include_manifest:
        shutil.copy2(source_dir / "manifest.json", target_dir / "manifest.json")
