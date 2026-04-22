from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import duckdb
import pytest

from pricing_foundation.schema import EXPECTED_TABLES, SCHEMA_NAME, initialize_schema


@pytest.fixture()
def connection(request: pytest.FixtureRequest):
    project_root = Path(__file__).resolve().parents[1]
    db_dir = project_root / ".tmp" / "test_dbs"
    db_dir.mkdir(parents=True, exist_ok=True)
    db_path = db_dir / f"{request.node.name}_{uuid4().hex}.duckdb"
    conn = duckdb.connect(str(db_path))
    initialize_schema(conn)
    try:
        yield conn
    finally:
        conn.close()
        if db_path.exists():
            db_path.unlink()


def seed_core_records(conn: duckdb.DuckDBPyConnection) -> None:
    conn.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.accounts (
            account_id,
            account_external_id,
            account_name,
            segment,
            sales_region
        ) VALUES (1, 'ACC-001', 'Acme Logistics', 'enterprise', 'na')
        """
    )
    conn.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.products (
            product_id,
            product_sku,
            product_name,
            product_family,
            pricing_model,
            is_bundle
        ) VALUES
            (10, 'SKU-CORE', 'Trade Visibility Cloud', 'visibility', 'subscription', FALSE),
            (11, 'SKU-AI', 'Carrier Exception AI', 'automation', 'transactional', FALSE),
            (12, 'SKU-IMP', 'Implementation Services', 'services', 'services', FALSE)
        """
    )
    conn.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.opportunities (
            opportunity_id,
            opportunity_external_id,
            account_id,
            opportunity_name,
            stage_name,
            outcome,
            lifecycle_type,
            segment,
            sales_region,
            close_date,
            created_date,
            contract_length_months,
            estimated_users,
            annual_transaction_estimate,
            implementation_complexity,
            support_tier_requested,
            competitor_pressure_score,
            total_quote_amount
        ) VALUES (
            100,
            'OPP-100',
            1,
            'Acme Global Rollout',
            'Closed Won',
            'won',
            'net_new',
            'enterprise',
            'na',
            DATE '2025-03-15',
            DATE '2025-01-20',
            36,
            250,
            1200000,
            'high',
            'premium',
            0.65,
            540000.00
        )
        """
    )


def test_initialize_schema_creates_expected_tables(connection: duckdb.DuckDBPyConnection) -> None:
    rows = connection.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = ?
        ORDER BY table_name
        """,
        [SCHEMA_NAME],
    ).fetchall()
    actual_tables = tuple(row[0] for row in rows)
    assert actual_tables == EXPECTED_TABLES


def test_contract_terms_includes_policy_fields(connection: duckdb.DuckDBPyConnection) -> None:
    rows = connection.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = ?
          AND table_name = 'contract_terms'
        ORDER BY ordinal_position
        """,
        [SCHEMA_NAME],
    ).fetchall()
    columns = {row[0] for row in rows}
    expected_policy_columns = {
        "payment_terms_days",
        "overage_policy_type",
        "volume_commitment_type",
        "renewal_uplift_pct",
        "termination_for_convenience_flag",
        "price_hold_months",
    }
    assert expected_policy_columns.issubset(columns)


def test_schema_supports_normalized_one_to_many_relationships(connection: duckdb.DuckDBPyConnection) -> None:
    seed_core_records(connection)

    connection.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.opportunity_line_items (
            line_item_id,
            opportunity_id,
            product_id,
            line_number,
            line_role,
            quantity,
            unit_price,
            annualized_amount,
            implementation_fee,
            transaction_fee_per_unit,
            committed_transaction_volume,
            discount_pct,
            included_in_bundle
        ) VALUES
            (1000, 100, 10, 1, 'base', 250, 1200.00, 300000.00, 0.00, NULL, NULL, 8.50, FALSE),
            (1001, 100, 11, 2, 'add_on', 1200000, 0.02, 24000.00, 0.00, 0.02, 1200000, 5.00, FALSE)
        """
    )
    connection.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.price_snapshots (
            price_snapshot_id,
            opportunity_id,
            snapshot_version,
            snapshot_date,
            pricing_stage,
            total_contract_value,
            annual_subscription_fee,
            implementation_fee,
            support_fee,
            transaction_fee_per_unit,
            discount_pct,
            contract_length_months
        ) VALUES
            (2000, 100, 1, DATE '2025-01-25', 'initial', 620000.00, 320000.00, 90000.00, 18000.00, 0.025, 2.00, 36),
            (2001, 100, 2, DATE '2025-03-10', 'final', 540000.00, 300000.00, 75000.00, 15000.00, 0.020, 8.50, 36)
        """
    )
    connection.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.competitors (
            competitor_id,
            competitor_name,
            competitor_category
        ) VALUES
            (300, 'GlobalFlow', 'platform'),
            (301, 'ShipChain Pro', 'point_solution')
        """
    )
    connection.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.opportunity_competitors (
            opportunity_competitor_id,
            opportunity_id,
            competitor_id,
            is_primary_competitor,
            perceived_strength,
            price_positioning
        ) VALUES
            (4000, 100, 300, TRUE, 'high', 'lower'),
            (4001, 100, 301, FALSE, 'medium', 'similar')
        """
    )
    connection.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.contracts (
            contract_id,
            contract_external_id,
            opportunity_id,
            account_id,
            contract_status,
            signature_date,
            start_date,
            end_date,
            auto_renewal,
            renewal_notice_days,
            billing_frequency
        ) VALUES (
            500,
            'CTR-500',
            100,
            1,
            'active',
            DATE '2025-03-20',
            DATE '2025-04-01',
            DATE '2028-03-31',
            TRUE,
            90,
            'annual'
        )
        """
    )
    connection.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.contract_terms (
            contract_term_id,
            contract_id,
            term_sequence,
            effective_start_date,
            effective_end_date,
            term_length_months,
            payment_terms_days,
            overage_policy_type,
            volume_commitment_type,
            annual_subscription_fee,
            implementation_fee,
            support_tier,
            support_fee,
            transaction_fee_per_unit,
            committed_transaction_volume,
            ramp_discount_pct,
            renewal_uplift_pct,
            price_escalator_pct
            ,
            termination_for_convenience_flag,
            price_hold_months
        ) VALUES
            (6000, 500, 1, DATE '2025-04-01', DATE '2026-03-31', 12, 45, 'tiered_overage', 'ramp_commit', 280000.00, 75000.00, 'premium', 15000.00, 0.020, 1200000, 8.50, 4.00, 0.00, FALSE, 12),
            (6001, 500, 2, DATE '2026-04-01', DATE '2027-03-31', 12, 45, 'per_unit_overage', 'hard_commit', 288400.00, 0.00, 'premium', 15450.00, 0.020, 1250000, 0.00, 5.00, 3.00, FALSE, 0)
        """
    )
    connection.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.win_loss_details (
            opportunity_id,
            outcome,
            primary_win_reason,
            champion_strength,
            procurement_friction_flag,
            competitor_capture_completeness,
            record_completeness_score
        ) VALUES (
            100,
            'won',
            'Global footprint fit and stronger implementation plan',
            'strong',
            FALSE,
            'high',
            0.95
        )
        """
    )
    connection.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.usage_metrics (
            usage_metric_id,
            account_id,
            contract_id,
            product_id,
            metric_period_start,
            metric_period_end,
            metric_name,
            metric_value,
            metric_unit,
            data_source
        ) VALUES
            (7000, 1, 500, 10, DATE '2025-04-01', DATE '2025-04-30', 'active_users', 238, 'users', 'synthetic_usage_feed'),
            (7001, 1, 500, 11, DATE '2025-04-01', DATE '2025-04-30', 'processed_transactions', 101245, 'transactions', 'synthetic_usage_feed')
        """
    )

    assert connection.execute(
        f"SELECT COUNT(*) FROM {SCHEMA_NAME}.opportunity_line_items WHERE opportunity_id = 100"
    ).fetchone()[0] == 2
    assert connection.execute(
        f"SELECT COUNT(*) FROM {SCHEMA_NAME}.price_snapshots WHERE opportunity_id = 100"
    ).fetchone()[0] == 2
    assert connection.execute(
        f"SELECT COUNT(*) FROM {SCHEMA_NAME}.opportunity_competitors WHERE opportunity_id = 100"
    ).fetchone()[0] == 2
    assert connection.execute(
        f"SELECT COUNT(*) FROM {SCHEMA_NAME}.contract_terms WHERE contract_id = 500"
    ).fetchone()[0] == 2


def test_unique_and_check_constraints_are_enforced(connection: duckdb.DuckDBPyConnection) -> None:
    seed_core_records(connection)

    with pytest.raises(Exception):
        connection.execute(
            f"""
            INSERT INTO {SCHEMA_NAME}.accounts (
                account_id,
                account_external_id,
                account_name,
                segment,
                sales_region
            ) VALUES (2, 'ACC-001', 'Duplicate External ID', 'enterprise', 'na')
            """
        )

    with pytest.raises(Exception):
        connection.execute(
            f"""
            INSERT INTO {SCHEMA_NAME}.opportunities (
                opportunity_id,
                opportunity_external_id,
                account_id,
                opportunity_name,
                stage_name,
                outcome,
                lifecycle_type,
                segment,
                sales_region,
                close_date,
                created_date
            ) VALUES (
                101,
                'OPP-101',
                1,
                'Invalid Lifecycle Example',
                'Discovery',
                'open',
                'upsell',
                'enterprise',
                'na',
                DATE '2025-06-01',
                DATE '2025-05-01'
            )
            """
        )


def test_contract_term_sequence_must_be_unique_per_contract(connection: duckdb.DuckDBPyConnection) -> None:
    seed_core_records(connection)
    connection.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.contracts (
            contract_id,
            contract_external_id,
            opportunity_id,
            account_id,
            contract_status,
            start_date,
            end_date,
            billing_frequency
        ) VALUES (
            501,
            'CTR-501',
            100,
            1,
            'draft',
            DATE '2025-05-01',
            DATE '2026-04-30',
            'annual'
        )
        """
    )
    connection.execute(
        f"""
        INSERT INTO {SCHEMA_NAME}.contract_terms (
            contract_term_id,
            contract_id,
            term_sequence,
            effective_start_date,
            effective_end_date,
            term_length_months
        ) VALUES (
            6100,
            501,
            1,
            DATE '2025-05-01',
            DATE '2026-04-30',
            12
        )
        """
    )

    with pytest.raises(Exception):
        connection.execute(
            f"""
            INSERT INTO {SCHEMA_NAME}.contract_terms (
                contract_term_id,
                contract_id,
                term_sequence,
                effective_start_date,
                effective_end_date,
                term_length_months
            ) VALUES (
                6101,
                501,
                1,
                DATE '2026-05-01',
                DATE '2027-04-30',
                12
            )
            """
        )
