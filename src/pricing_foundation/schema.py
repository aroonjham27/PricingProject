from __future__ import annotations

from pathlib import Path
from typing import Iterable

SCHEMA_NAME = "core"

EXPECTED_TABLES = (
    "accounts",
    "competitors",
    "contract_terms",
    "contracts",
    "opportunities",
    "opportunity_competitors",
    "opportunity_line_items",
    "price_snapshots",
    "products",
    "usage_metrics",
    "win_loss_details",
)

DDL_STATEMENTS = (
    f"CREATE SCHEMA IF NOT EXISTS {SCHEMA_NAME};",
    f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA_NAME}.accounts (
        account_id BIGINT PRIMARY KEY,
        account_external_id VARCHAR NOT NULL UNIQUE,
        account_name VARCHAR NOT NULL,
        parent_account_id BIGINT NULL,
        segment VARCHAR NOT NULL CHECK (segment IN ('smb', 'mid_market', 'enterprise', 'strategic')),
        industry VARCHAR NULL,
        sales_region VARCHAR NOT NULL CHECK (sales_region IN ('na', 'emea', 'apac', 'latam')),
        country_code VARCHAR NULL,
        employee_band VARCHAR NULL,
        annual_revenue_band VARCHAR NULL,
        customer_status VARCHAR NOT NULL DEFAULT 'prospect'
            CHECK (customer_status IN ('prospect', 'customer', 'former_customer')),
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (parent_account_id) REFERENCES {SCHEMA_NAME}.accounts(account_id)
    );
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA_NAME}.products (
        product_id BIGINT PRIMARY KEY,
        product_sku VARCHAR NOT NULL UNIQUE,
        product_name VARCHAR NOT NULL,
        product_family VARCHAR NOT NULL,
        pricing_model VARCHAR NOT NULL
            CHECK (pricing_model IN ('subscription', 'transactional', 'services', 'support')),
        is_bundle BOOLEAN NOT NULL DEFAULT FALSE,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        launch_date DATE NULL,
        retire_date DATE NULL
    );
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA_NAME}.opportunities (
        opportunity_id BIGINT PRIMARY KEY,
        opportunity_external_id VARCHAR NOT NULL UNIQUE,
        account_id BIGINT NOT NULL,
        opportunity_name VARCHAR NOT NULL,
        stage_name VARCHAR NOT NULL,
        outcome VARCHAR NOT NULL CHECK (outcome IN ('won', 'lost', 'open')),
        lifecycle_type VARCHAR NOT NULL CHECK (lifecycle_type IN ('net_new', 'renewal', 'expansion')),
        segment VARCHAR NOT NULL CHECK (segment IN ('smb', 'mid_market', 'enterprise', 'strategic')),
        sales_region VARCHAR NOT NULL CHECK (sales_region IN ('na', 'emea', 'apac', 'latam')),
        close_date DATE NOT NULL,
        created_date DATE NOT NULL,
        expected_start_date DATE NULL,
        contract_length_months INTEGER NULL CHECK (contract_length_months IS NULL OR contract_length_months > 0),
        currency_code VARCHAR NOT NULL DEFAULT 'USD',
        estimated_users INTEGER NULL CHECK (estimated_users IS NULL OR estimated_users >= 0),
        annual_transaction_estimate BIGINT NULL CHECK (
            annual_transaction_estimate IS NULL OR annual_transaction_estimate >= 0
        ),
        implementation_complexity VARCHAR NULL CHECK (
            implementation_complexity IS NULL OR implementation_complexity IN ('low', 'medium', 'high')
        ),
        support_tier_requested VARCHAR NULL CHECK (
            support_tier_requested IS NULL OR support_tier_requested IN ('standard', 'premium', 'enterprise')
        ),
        competitor_pressure_score DECIMAL(5, 2) NULL CHECK (
            competitor_pressure_score IS NULL
            OR competitor_pressure_score BETWEEN 0.00 AND 1.00
        ),
        total_quote_amount DECIMAL(18, 2) NULL CHECK (total_quote_amount IS NULL OR total_quote_amount >= 0),
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (account_id) REFERENCES {SCHEMA_NAME}.accounts(account_id)
    );
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA_NAME}.opportunity_line_items (
        line_item_id BIGINT PRIMARY KEY,
        opportunity_id BIGINT NOT NULL,
        product_id BIGINT NOT NULL,
        line_number INTEGER NOT NULL,
        line_role VARCHAR NOT NULL CHECK (
            line_role IN ('base', 'add_on', 'bundle_component', 'services', 'support')
        ),
        quantity DECIMAL(18, 2) NULL CHECK (quantity IS NULL OR quantity >= 0),
        unit_price DECIMAL(18, 2) NULL CHECK (unit_price IS NULL OR unit_price >= 0),
        annualized_amount DECIMAL(18, 2) NULL CHECK (annualized_amount IS NULL OR annualized_amount >= 0),
        implementation_fee DECIMAL(18, 2) NULL CHECK (implementation_fee IS NULL OR implementation_fee >= 0),
        transaction_fee_per_unit DECIMAL(18, 6) NULL CHECK (
            transaction_fee_per_unit IS NULL OR transaction_fee_per_unit >= 0
        ),
        committed_transaction_volume BIGINT NULL CHECK (
            committed_transaction_volume IS NULL OR committed_transaction_volume >= 0
        ),
        discount_pct DECIMAL(5, 2) NULL CHECK (discount_pct IS NULL OR discount_pct BETWEEN 0 AND 100),
        included_in_bundle BOOLEAN NOT NULL DEFAULT FALSE,
        FOREIGN KEY (opportunity_id) REFERENCES {SCHEMA_NAME}.opportunities(opportunity_id),
        FOREIGN KEY (product_id) REFERENCES {SCHEMA_NAME}.products(product_id),
        UNIQUE (opportunity_id, line_number)
    );
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA_NAME}.competitors (
        competitor_id BIGINT PRIMARY KEY,
        competitor_name VARCHAR NOT NULL UNIQUE,
        competitor_category VARCHAR NULL,
        is_active BOOLEAN NOT NULL DEFAULT TRUE
    );
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA_NAME}.opportunity_competitors (
        opportunity_competitor_id BIGINT PRIMARY KEY,
        opportunity_id BIGINT NOT NULL,
        competitor_id BIGINT NOT NULL,
        is_primary_competitor BOOLEAN NOT NULL DEFAULT FALSE,
        perceived_strength VARCHAR NULL CHECK (
            perceived_strength IS NULL OR perceived_strength IN ('low', 'medium', 'high')
        ),
        price_positioning VARCHAR NULL CHECK (
            price_positioning IS NULL OR price_positioning IN ('lower', 'similar', 'higher', 'unknown')
        ),
        capture_notes VARCHAR NULL,
        FOREIGN KEY (opportunity_id) REFERENCES {SCHEMA_NAME}.opportunities(opportunity_id),
        FOREIGN KEY (competitor_id) REFERENCES {SCHEMA_NAME}.competitors(competitor_id),
        UNIQUE (opportunity_id, competitor_id)
    );
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA_NAME}.price_snapshots (
        price_snapshot_id BIGINT PRIMARY KEY,
        opportunity_id BIGINT NOT NULL,
        snapshot_version INTEGER NOT NULL,
        snapshot_date DATE NOT NULL,
        pricing_stage VARCHAR NOT NULL CHECK (
            pricing_stage IN ('initial', 'negotiation', 'approval', 'final')
        ),
        total_contract_value DECIMAL(18, 2) NULL CHECK (total_contract_value IS NULL OR total_contract_value >= 0),
        annual_subscription_fee DECIMAL(18, 2) NULL CHECK (
            annual_subscription_fee IS NULL OR annual_subscription_fee >= 0
        ),
        implementation_fee DECIMAL(18, 2) NULL CHECK (implementation_fee IS NULL OR implementation_fee >= 0),
        support_fee DECIMAL(18, 2) NULL CHECK (support_fee IS NULL OR support_fee >= 0),
        transaction_fee_per_unit DECIMAL(18, 6) NULL CHECK (
            transaction_fee_per_unit IS NULL OR transaction_fee_per_unit >= 0
        ),
        discount_pct DECIMAL(5, 2) NULL CHECK (discount_pct IS NULL OR discount_pct BETWEEN 0 AND 100),
        contract_length_months INTEGER NULL CHECK (contract_length_months IS NULL OR contract_length_months > 0),
        pricing_notes VARCHAR NULL,
        FOREIGN KEY (opportunity_id) REFERENCES {SCHEMA_NAME}.opportunities(opportunity_id),
        UNIQUE (opportunity_id, snapshot_version)
    );
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA_NAME}.contracts (
        contract_id BIGINT PRIMARY KEY,
        contract_external_id VARCHAR NOT NULL UNIQUE,
        opportunity_id BIGINT NOT NULL,
        account_id BIGINT NOT NULL,
        contract_status VARCHAR NOT NULL CHECK (
            contract_status IN ('draft', 'active', 'expired', 'terminated')
        ),
        signature_date DATE NULL,
        start_date DATE NOT NULL,
        end_date DATE NOT NULL,
        auto_renewal BOOLEAN NOT NULL DEFAULT FALSE,
        renewal_notice_days INTEGER NULL CHECK (renewal_notice_days IS NULL OR renewal_notice_days >= 0),
        billing_frequency VARCHAR NOT NULL CHECK (
            billing_frequency IN ('annual', 'quarterly', 'monthly', 'upfront')
        ),
        currency_code VARCHAR NOT NULL DEFAULT 'USD',
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (opportunity_id) REFERENCES {SCHEMA_NAME}.opportunities(opportunity_id),
        FOREIGN KEY (account_id) REFERENCES {SCHEMA_NAME}.accounts(account_id),
        CHECK (end_date >= start_date)
    );
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA_NAME}.contract_terms (
        contract_term_id BIGINT PRIMARY KEY,
        contract_id BIGINT NOT NULL,
        term_sequence INTEGER NOT NULL CHECK (term_sequence > 0),
        effective_start_date DATE NOT NULL,
        effective_end_date DATE NOT NULL,
        term_length_months INTEGER NOT NULL CHECK (term_length_months > 0),
        payment_terms_days INTEGER NULL CHECK (payment_terms_days IS NULL OR payment_terms_days >= 0),
        overage_policy_type VARCHAR NULL CHECK (
            overage_policy_type IS NULL OR overage_policy_type IN (
                'none',
                'hard_cap',
                'per_unit_overage',
                'tiered_overage',
                'true_up'
            )
        ),
        volume_commitment_type VARCHAR NULL CHECK (
            volume_commitment_type IS NULL OR volume_commitment_type IN (
                'none',
                'soft_commit',
                'hard_commit',
                'ramp_commit'
            )
        ),
        annual_subscription_fee DECIMAL(18, 2) NULL CHECK (
            annual_subscription_fee IS NULL OR annual_subscription_fee >= 0
        ),
        implementation_fee DECIMAL(18, 2) NULL CHECK (implementation_fee IS NULL OR implementation_fee >= 0),
        support_tier VARCHAR NULL CHECK (
            support_tier IS NULL OR support_tier IN ('standard', 'premium', 'enterprise')
        ),
        support_fee DECIMAL(18, 2) NULL CHECK (support_fee IS NULL OR support_fee >= 0),
        transaction_fee_per_unit DECIMAL(18, 6) NULL CHECK (
            transaction_fee_per_unit IS NULL OR transaction_fee_per_unit >= 0
        ),
        committed_transaction_volume BIGINT NULL CHECK (
            committed_transaction_volume IS NULL OR committed_transaction_volume >= 0
        ),
        ramp_discount_pct DECIMAL(5, 2) NULL CHECK (
            ramp_discount_pct IS NULL OR ramp_discount_pct BETWEEN 0 AND 100
        ),
        renewal_uplift_pct DECIMAL(5, 2) NULL CHECK (
            renewal_uplift_pct IS NULL OR renewal_uplift_pct BETWEEN 0 AND 100
        ),
        price_escalator_pct DECIMAL(5, 2) NULL CHECK (
            price_escalator_pct IS NULL OR price_escalator_pct BETWEEN 0 AND 100
        ),
        termination_for_convenience_flag BOOLEAN NULL,
        price_hold_months INTEGER NULL CHECK (price_hold_months IS NULL OR price_hold_months >= 0),
        service_level_notes VARCHAR NULL,
        FOREIGN KEY (contract_id) REFERENCES {SCHEMA_NAME}.contracts(contract_id),
        UNIQUE (contract_id, term_sequence),
        CHECK (effective_end_date >= effective_start_date)
    );
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA_NAME}.win_loss_details (
        opportunity_id BIGINT PRIMARY KEY,
        outcome VARCHAR NOT NULL CHECK (outcome IN ('won', 'lost')),
        primary_loss_reason VARCHAR NULL CHECK (
            primary_loss_reason IS NULL OR primary_loss_reason IN (
                'price',
                'competitor',
                'no_decision',
                'budget',
                'product_gap',
                'timing',
                'procurement_legal_friction',
                'weak_champion_internal_politics'
            )
        ),
        primary_win_reason VARCHAR NULL,
        loss_reason_detail VARCHAR NULL,
        decision_process_notes VARCHAR NULL,
        champion_strength VARCHAR NULL CHECK (
            champion_strength IS NULL OR champion_strength IN ('strong', 'mixed', 'weak', 'unknown')
        ),
        procurement_friction_flag BOOLEAN NULL,
        competitor_capture_completeness VARCHAR NULL CHECK (
            competitor_capture_completeness IS NULL OR competitor_capture_completeness IN ('high', 'medium', 'low')
        ),
        record_completeness_score DECIMAL(5, 2) NULL CHECK (
            record_completeness_score IS NULL
            OR record_completeness_score BETWEEN 0.00 AND 1.00
        ),
        captured_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (opportunity_id) REFERENCES {SCHEMA_NAME}.opportunities(opportunity_id)
    );
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {SCHEMA_NAME}.usage_metrics (
        usage_metric_id BIGINT PRIMARY KEY,
        account_id BIGINT NOT NULL,
        contract_id BIGINT NULL,
        product_id BIGINT NOT NULL,
        metric_period_start DATE NOT NULL,
        metric_period_end DATE NOT NULL,
        metric_name VARCHAR NOT NULL,
        metric_value DOUBLE NOT NULL,
        metric_unit VARCHAR NOT NULL CHECK (
            metric_unit IN ('transactions', 'users', 'api_calls', 'documents', 'shipments')
        ),
        data_source VARCHAR NULL,
        FOREIGN KEY (account_id) REFERENCES {SCHEMA_NAME}.accounts(account_id),
        FOREIGN KEY (contract_id) REFERENCES {SCHEMA_NAME}.contracts(contract_id),
        FOREIGN KEY (product_id) REFERENCES {SCHEMA_NAME}.products(product_id),
        CHECK (metric_period_end >= metric_period_start),
        UNIQUE (account_id, contract_id, product_id, metric_name, metric_period_start, metric_period_end)
    );
    """,
)


def iter_schema_statements() -> Iterable[str]:
    """Yield each DDL statement in creation order."""

    return DDL_STATEMENTS


def initialize_schema(connection) -> None:
    """Create the analytical base schema in an open DuckDB connection."""

    for statement in iter_schema_statements():
        connection.execute(statement)


def default_database_path(project_root: Path | None = None) -> Path:
    """Return the default local DuckDB file path."""

    root = project_root or Path(__file__).resolve().parents[2]
    return root / "data" / "pricing_foundation.duckdb"
