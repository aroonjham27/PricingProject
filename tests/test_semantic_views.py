from __future__ import annotations

import duckdb

from pricing_foundation.seed.io import load_seed_directory
from pricing_foundation.semantic import REQUIRED_VIEWS, SEMANTIC_SCHEMA_NAME, initialize_semantic_views
from conftest import PROJECT_ROOT, make_workspace_path


def build_semantic_connection():
    workspace = make_workspace_path("semantic_views")
    db_path = workspace / "semantic_views.duckdb"
    connection = duckdb.connect(str(db_path))
    load_seed_directory(connection, PROJECT_ROOT / "data" / "seed")
    initialize_semantic_views(connection)
    return connection


def test_required_views_compile_and_exist():
    connection = build_semantic_connection()
    try:
        view_rows = connection.execute(
            f"""
            SELECT table_name
            FROM information_schema.views
            WHERE table_schema = '{SEMANTIC_SCHEMA_NAME}'
            ORDER BY table_name
            """
        ).fetchall()
    finally:
        connection.close()

    actual = {row[0] for row in view_rows}
    for view_name in REQUIRED_VIEWS:
        assert view_name in actual


def test_governed_view_row_counts_are_sensible():
    connection = build_semantic_connection()
    try:
        opportunity_count = connection.execute("SELECT COUNT(*) FROM core.opportunities").fetchone()[0]
        contract_count = connection.execute("SELECT COUNT(*) FROM core.contracts").fetchone()[0]

        deal_summary_count = connection.execute(
            "SELECT COUNT(*) FROM semantic.vw_deal_summary"
        ).fetchone()[0]
        pricing_inputs_count = connection.execute(
            "SELECT COUNT(*) FROM semantic.vw_pricing_inputs"
        ).fetchone()[0]
        win_loss_count = connection.execute(
            "SELECT COUNT(*) FROM semantic.vw_win_loss_analysis"
        ).fetchone()[0]
        visualization_count = connection.execute(
            "SELECT COUNT(*) FROM semantic.vw_visualization_facts"
        ).fetchone()[0]
        contract_terms_count = connection.execute(
            "SELECT COUNT(*) FROM semantic.vw_contract_terms_summary"
        ).fetchone()[0]
    finally:
        connection.close()

    assert deal_summary_count == opportunity_count
    assert pricing_inputs_count == opportunity_count
    assert win_loss_count == opportunity_count
    assert visualization_count == opportunity_count
    assert contract_terms_count == contract_count


def test_pricing_inputs_expose_usable_benchmark_population():
    connection = build_semantic_connection()
    try:
        stats = connection.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE pricing_benchmark_ready_flag) AS benchmark_ready_count,
                AVG(CASE WHEN pricing_benchmark_ready_flag THEN total_contract_value END) AS avg_tcv,
                AVG(CASE WHEN pricing_benchmark_ready_flag THEN effective_discount_pct END) AS avg_discount,
                AVG(CASE WHEN pricing_benchmark_ready_flag THEN price_per_user END) AS avg_price_per_user
            FROM semantic.vw_pricing_inputs
            """
        ).fetchone()
    finally:
        connection.close()

    benchmark_ready_count, avg_tcv, avg_discount, avg_price_per_user = stats
    assert benchmark_ready_count >= 300
    assert avg_tcv is not None and avg_tcv > 100000
    assert avg_discount is not None and 0 < avg_discount < 30
    assert avg_price_per_user is not None and avg_price_per_user > 0


def test_lost_deal_missingness_is_preserved():
    connection = build_semantic_connection()
    try:
        stats = connection.execute(
            """
            SELECT
                AVG(CASE WHEN outcome = 'won' THEN pricing_detail_completeness_pct END) AS won_pricing_completeness,
                AVG(CASE WHEN outcome = 'lost' THEN pricing_detail_completeness_pct END) AS lost_pricing_completeness,
                AVG(CASE WHEN outcome = 'won' THEN term_detail_completeness_pct END) AS won_term_completeness,
                AVG(CASE WHEN outcome = 'won' AND term_detail_completeness_pct IS NULL THEN 1.0 ELSE 0.0 END) AS won_term_null_rate,
                AVG(CASE WHEN outcome = 'lost' AND term_detail_completeness_pct IS NULL THEN 1.0 ELSE 0.0 END) AS lost_term_null_rate,
                AVG(CASE WHEN outcome = 'lost' AND primary_loss_reason IS NULL THEN 1.0 ELSE 0.0 END) AS lost_missing_reason_rate,
                AVG(CASE WHEN outcome = 'lost' AND mature_pricing_flag THEN 1.0 ELSE 0.0 END) AS lost_mature_pricing_rate
            FROM semantic.vw_deal_summary
            """
        ).fetchone()
    finally:
        connection.close()

    (
        won_pricing_completeness,
        lost_pricing_completeness,
        won_term_completeness,
        won_term_null_rate,
        lost_term_null_rate,
        lost_missing_reason_rate,
        lost_mature_pricing_rate,
    ) = stats
    assert won_pricing_completeness > lost_pricing_completeness
    assert won_term_completeness is not None and won_term_completeness >= 0.80
    assert lost_term_null_rate > won_term_null_rate
    assert lost_missing_reason_rate >= 0.05
    assert lost_mature_pricing_rate < 0.60


def test_business_logic_flags_are_internally_consistent():
    connection = build_semantic_connection()
    try:
        violations = connection.execute(
            """
            SELECT COUNT(*)
            FROM semantic.vw_pricing_inputs
            WHERE pricing_benchmark_ready_flag
              AND (
                    outcome <> 'won'
                 OR NOT mature_pricing_flag
                 OR total_contract_value IS NULL
                 OR effective_discount_pct IS NULL
                 OR term_months IS NULL
              )
            """
        ).fetchone()[0]
        custom_term_gap = connection.execute(
            """
            SELECT
                AVG(CASE WHEN segment = 'enterprise' THEN CASE WHEN custom_terms_flag THEN 1.0 ELSE 0.0 END END)
                - AVG(CASE WHEN segment = 'smb' THEN CASE WHEN custom_terms_flag THEN 1.0 ELSE 0.0 END END)
            FROM semantic.vw_contract_terms_summary
            WHERE segment IN ('enterprise', 'smb')
            """
        ).fetchone()[0]
    finally:
        connection.close()

    assert violations == 0
    assert custom_term_gap is not None and custom_term_gap >= 0.35


def test_common_governed_queries_work_without_raw_joins():
    connection = build_semantic_connection()
    try:
        visualization_rows = connection.execute(
            """
            SELECT
                segment,
                sales_region,
                COUNT(*) AS deal_count,
                AVG(total_contract_value) AS avg_tcv
            FROM semantic.vw_visualization_facts
            WHERE total_contract_value IS NOT NULL
            GROUP BY segment, sales_region
            HAVING COUNT(*) > 0
            ORDER BY deal_count DESC, avg_tcv DESC
            LIMIT 10
            """
        ).fetchall()
        benchmark_rows = connection.execute(
            """
            SELECT
                segment,
                primary_product_family,
                COUNT(*) AS deal_count,
                AVG(effective_discount_pct) AS avg_discount_pct
            FROM semantic.vw_pricing_inputs
            WHERE pricing_benchmark_ready_flag
            GROUP BY segment, primary_product_family
            HAVING COUNT(*) >= 3
            ORDER BY deal_count DESC
            LIMIT 10
            """
        ).fetchall()
    finally:
        connection.close()

    assert len(visualization_rows) > 0
    assert len(benchmark_rows) > 0
