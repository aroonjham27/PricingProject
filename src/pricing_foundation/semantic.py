from __future__ import annotations

from pathlib import Path
from typing import Iterable

SEMANTIC_SCHEMA_NAME = "semantic"

REQUIRED_VIEWS = (
    "vw_deal_summary",
    "vw_pricing_inputs",
    "vw_win_loss_analysis",
    "vw_contract_terms_summary",
    "vw_visualization_facts",
)

SEMANTIC_DDL_STATEMENTS = (
    f"CREATE SCHEMA IF NOT EXISTS {SEMANTIC_SCHEMA_NAME};",
    f"""
    CREATE OR REPLACE VIEW {SEMANTIC_SCHEMA_NAME}.vw_helper_product_rollup AS
    SELECT
        li.opportunity_id,
        COUNT(*) AS line_item_count,
        COUNT(DISTINCT CASE WHEN p.pricing_model NOT IN ('services', 'support') THEN li.product_id END) AS commercial_product_count,
        COUNT(DISTINCT p.product_family) AS product_family_count,
        MAX(CASE WHEN li.line_number = 1 THEN p.product_family END) AS primary_product_family,
        MAX(CASE WHEN li.line_number = 1 THEN p.product_name END) AS primary_product_name,
        STRING_AGG(DISTINCT p.product_family, ', ') AS product_family_list,
        STRING_AGG(DISTINCT p.product_name, ' | ') AS product_name_list,
        CASE WHEN MAX(CASE WHEN p.is_bundle OR p.product_family = 'bundle' THEN 1 ELSE 0 END) = 1 THEN TRUE ELSE FALSE END AS bundle_flag,
        CASE WHEN MAX(CASE WHEN p.pricing_model = 'transactional' THEN 1 ELSE 0 END) = 1 THEN TRUE ELSE FALSE END AS transaction_component_flag,
        CASE WHEN MAX(CASE WHEN p.pricing_model = 'services' OR li.line_role = 'services' THEN 1 ELSE 0 END) = 1 THEN TRUE ELSE FALSE END AS services_included_flag,
        CASE WHEN MAX(CASE WHEN p.pricing_model = 'support' OR li.line_role = 'support' THEN 1 ELSE 0 END) = 1 THEN TRUE ELSE FALSE END AS support_included_flag,
        ROUND(SUM(COALESCE(li.annualized_amount, 0)), 2) AS line_annualized_amount,
        ROUND(SUM(COALESCE(li.implementation_fee, 0)), 2) AS line_implementation_fee,
        SUM(COALESCE(li.committed_transaction_volume, 0)) AS total_committed_transaction_volume
    FROM core.opportunity_line_items AS li
    JOIN core.products AS p
        ON p.product_id = li.product_id
    GROUP BY li.opportunity_id;
    """,
    f"""
    CREATE OR REPLACE VIEW {SEMANTIC_SCHEMA_NAME}.vw_helper_competitor_rollup AS
    SELECT
        oc.opportunity_id,
        COUNT(*) AS competitor_count,
        CASE WHEN COUNT(*) > 0 THEN TRUE ELSE FALSE END AS competitor_present_flag,
        MAX(CASE WHEN oc.is_primary_competitor THEN c.competitor_name END) AS primary_competitor_name,
        MAX(CASE WHEN oc.is_primary_competitor THEN oc.perceived_strength END) AS primary_competitor_strength,
        MAX(CASE WHEN oc.is_primary_competitor THEN oc.price_positioning END) AS primary_competitor_price_positioning,
        STRING_AGG(DISTINCT c.competitor_name, ', ') AS competitor_name_list
    FROM core.opportunity_competitors AS oc
    JOIN core.competitors AS c
        ON c.competitor_id = oc.competitor_id
    GROUP BY oc.opportunity_id;
    """,
    f"""
    CREATE OR REPLACE VIEW {SEMANTIC_SCHEMA_NAME}.vw_helper_latest_pricing AS
    WITH ranked AS (
        SELECT
            ps.*,
            ROW_NUMBER() OVER (
                PARTITION BY ps.opportunity_id
                ORDER BY
                    CASE WHEN ps.pricing_stage = 'final' THEN 1 ELSE 0 END DESC,
                    ps.snapshot_version DESC,
                    ps.snapshot_date DESC
            ) AS pricing_rank,
            COUNT(*) OVER (PARTITION BY ps.opportunity_id) AS snapshot_count,
            MAX(CASE WHEN ps.pricing_stage = 'final' THEN 1 ELSE 0 END) OVER (PARTITION BY ps.opportunity_id) AS final_snapshot_present_int
        FROM core.price_snapshots AS ps
    )
    SELECT
        opportunity_id,
        snapshot_version AS selected_snapshot_version,
        snapshot_date AS selected_snapshot_date,
        pricing_stage AS selected_pricing_stage,
        snapshot_count,
        CASE WHEN final_snapshot_present_int = 1 THEN TRUE ELSE FALSE END AS final_snapshot_present_flag,
        total_contract_value AS latest_pricing_total_contract_value,
        annual_subscription_fee AS latest_annual_subscription_fee,
        implementation_fee AS latest_pricing_implementation_fee,
        support_fee AS latest_support_fee,
        transaction_fee_per_unit AS latest_transaction_fee_per_unit,
        discount_pct AS effective_discount_pct,
        contract_length_months AS pricing_term_months,
        CASE
            WHEN (
                CASE WHEN total_contract_value IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN annual_subscription_fee IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN implementation_fee IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN support_fee IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN discount_pct IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN contract_length_months IS NOT NULL THEN 1 ELSE 0 END
            ) / 6.0 >= 0.83
            THEN ROUND((
                CASE WHEN total_contract_value IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN annual_subscription_fee IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN implementation_fee IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN support_fee IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN discount_pct IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN contract_length_months IS NOT NULL THEN 1 ELSE 0 END
            ) / 6.0, 4)
            ELSE ROUND((
                CASE WHEN total_contract_value IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN annual_subscription_fee IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN implementation_fee IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN support_fee IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN discount_pct IS NOT NULL THEN 1 ELSE 0 END
                + CASE WHEN contract_length_months IS NOT NULL THEN 1 ELSE 0 END
            ) / 6.0, 4)
        END AS pricing_detail_completeness_pct,
        CASE
            WHEN (
                final_snapshot_present_int = 1 OR snapshot_count >= 3
            )
            AND total_contract_value IS NOT NULL
            AND annual_subscription_fee IS NOT NULL
            AND discount_pct IS NOT NULL
            AND contract_length_months IS NOT NULL
            THEN TRUE
            ELSE FALSE
        END AS mature_pricing_flag
    FROM ranked
    WHERE pricing_rank = 1;
    """,
    f"""
    CREATE OR REPLACE VIEW {SEMANTIC_SCHEMA_NAME}.vw_helper_contract_summary AS
    WITH term_metrics AS (
        SELECT
            ct.contract_id,
            COUNT(*) AS term_row_count,
            SUM(ct.term_length_months) AS summed_term_months,
            MIN(ct.effective_start_date) AS first_term_start_date,
            MAX(ct.effective_end_date) AS last_term_end_date,
            MAX(CASE WHEN ct.term_sequence = 1 THEN ct.payment_terms_days END) AS first_term_payment_terms_days,
            MAX(CASE WHEN ct.term_sequence = 1 THEN ct.overage_policy_type END) AS first_term_overage_policy_type,
            MAX(CASE WHEN ct.term_sequence = 1 THEN ct.volume_commitment_type END) AS first_term_volume_commitment_type,
            MAX(CASE WHEN ct.term_sequence = 1 THEN ct.support_tier END) AS first_term_support_tier,
            ROUND(MAX(CASE WHEN ct.term_sequence = 1 THEN COALESCE(ct.annual_subscription_fee, 0) + COALESCE(ct.support_fee, 0) END), 2) AS first_year_arr,
            ROUND(MAX(CASE WHEN ct.term_sequence = 1 THEN ct.annual_subscription_fee END), 2) AS first_year_subscription_fee,
            ROUND(MAX(CASE WHEN ct.term_sequence = 1 THEN ct.support_fee END), 2) AS first_year_support_fee,
            ROUND(AVG(ct.annual_subscription_fee), 2) AS avg_annual_subscription_fee,
            ROUND(AVG(COALESCE(ct.annual_subscription_fee, 0) + COALESCE(ct.support_fee, 0)), 2) AS avg_annual_recurring_value,
            ROUND(SUM(COALESCE(ct.implementation_fee, 0)), 2) AS total_implementation_fee,
            ROUND(SUM(
                COALESCE(ct.annual_subscription_fee, 0)
                + COALESCE(ct.support_fee, 0)
                + COALESCE(ct.implementation_fee, 0)
                + COALESCE(ct.transaction_fee_per_unit * ct.committed_transaction_volume, 0)
            ), 2) AS modeled_total_contract_value,
            ROUND(AVG(ct.price_escalator_pct), 2) AS avg_price_escalator_pct,
            ROUND(AVG(ct.renewal_uplift_pct), 2) AS avg_renewal_uplift_pct,
            ROUND(AVG(ct.payment_terms_days), 2) AS avg_payment_terms_days,
            MAX(ct.price_hold_months) AS max_price_hold_months,
            SUM(COALESCE(ct.committed_transaction_volume, 0)) AS total_committed_transaction_volume,
            CASE WHEN MAX(CASE WHEN ct.transaction_fee_per_unit IS NOT NULL THEN 1 ELSE 0 END) = 1 THEN TRUE ELSE FALSE END AS transaction_component_flag,
            CASE
                WHEN MAX(
                    CASE
                        WHEN ct.payment_terms_days > 30
                          OR ct.overage_policy_type IN ('tiered_overage', 'true_up')
                          OR ct.volume_commitment_type IN ('hard_commit', 'ramp_commit')
                          OR ct.termination_for_convenience_flag = TRUE
                          OR ct.price_hold_months >= 6
                          OR ct.service_level_notes IS NOT NULL
                        THEN 1 ELSE 0
                    END
                ) = 1
                THEN TRUE ELSE FALSE
            END AS custom_terms_flag,
            CASE WHEN MAX(CASE WHEN ct.termination_for_convenience_flag THEN 1 ELSE 0 END) = 1 THEN TRUE ELSE FALSE END AS termination_for_convenience_flag,
            ROUND(AVG(
                (
                    CASE WHEN ct.payment_terms_days IS NOT NULL THEN 1 ELSE 0 END
                    + CASE WHEN ct.overage_policy_type IS NOT NULL THEN 1 ELSE 0 END
                    + CASE WHEN ct.volume_commitment_type IS NOT NULL THEN 1 ELSE 0 END
                    + CASE WHEN ct.annual_subscription_fee IS NOT NULL THEN 1 ELSE 0 END
                    + CASE WHEN ct.support_tier IS NOT NULL THEN 1 ELSE 0 END
                    + CASE WHEN ct.support_fee IS NOT NULL THEN 1 ELSE 0 END
                    + CASE WHEN ct.renewal_uplift_pct IS NOT NULL THEN 1 ELSE 0 END
                    + CASE WHEN ct.price_escalator_pct IS NOT NULL THEN 1 ELSE 0 END
                    + CASE WHEN ct.price_hold_months IS NOT NULL THEN 1 ELSE 0 END
                ) / 9.0
            ), 4) AS term_detail_completeness_pct
        FROM core.contract_terms AS ct
        GROUP BY ct.contract_id
    )
    SELECT
        c.contract_id,
        c.contract_external_id,
        c.opportunity_id,
        c.account_id,
        c.contract_status,
        c.signature_date,
        c.start_date,
        c.end_date,
        c.auto_renewal,
        c.renewal_notice_days,
        c.billing_frequency,
        c.currency_code,
        tm.term_row_count,
        tm.summed_term_months AS contract_duration_months,
        tm.first_term_start_date,
        tm.last_term_end_date,
        tm.first_term_payment_terms_days,
        tm.first_term_overage_policy_type,
        tm.first_term_volume_commitment_type,
        tm.first_term_support_tier,
        tm.first_year_arr,
        tm.first_year_subscription_fee,
        tm.first_year_support_fee,
        tm.avg_annual_subscription_fee,
        tm.avg_annual_recurring_value,
        tm.total_implementation_fee,
        tm.modeled_total_contract_value,
        CASE
            WHEN tm.summed_term_months IS NOT NULL AND tm.summed_term_months > 0
            THEN ROUND(tm.modeled_total_contract_value / (tm.summed_term_months / 12.0), 2)
            ELSE NULL
        END AS annualized_contract_value,
        tm.avg_price_escalator_pct,
        tm.avg_renewal_uplift_pct,
        tm.avg_payment_terms_days,
        tm.max_price_hold_months,
        tm.total_committed_transaction_volume,
        tm.transaction_component_flag,
        tm.custom_terms_flag,
        tm.termination_for_convenience_flag,
        tm.term_detail_completeness_pct
    FROM core.contracts AS c
    JOIN term_metrics AS tm
        ON tm.contract_id = c.contract_id;
    """,
    f"""
    CREATE OR REPLACE VIEW {SEMANTIC_SCHEMA_NAME}.vw_helper_contract_by_opportunity AS
    SELECT
        opportunity_id,
        COUNT(*) AS contract_count,
        CASE WHEN COUNT(*) > 0 THEN TRUE ELSE FALSE END AS contract_present_flag,
        CASE WHEN MAX(CASE WHEN custom_terms_flag THEN 1 ELSE 0 END) = 1 THEN TRUE ELSE FALSE END AS custom_terms_flag,
        ROUND(AVG(term_detail_completeness_pct), 4) AS term_detail_completeness_pct,
        ROUND(SUM(modeled_total_contract_value), 2) AS modeled_total_contract_value,
        ROUND(AVG(annualized_contract_value), 2) AS annualized_contract_value,
        ROUND(SUM(total_implementation_fee), 2) AS total_implementation_fee,
        ROUND(AVG(avg_price_escalator_pct), 2) AS avg_price_escalator_pct,
        ROUND(AVG(avg_renewal_uplift_pct), 2) AS avg_renewal_uplift_pct
    FROM {SEMANTIC_SCHEMA_NAME}.vw_helper_contract_summary
    GROUP BY opportunity_id;
    """,
    f"""
    CREATE OR REPLACE VIEW {SEMANTIC_SCHEMA_NAME}.vw_helper_usage_by_opportunity AS
    SELECT
        c.opportunity_id,
        ROUND(AVG(CASE WHEN u.metric_name = 'active_users' THEN u.metric_value END), 2) AS avg_monthly_active_users,
        ROUND(AVG(CASE WHEN u.metric_name = 'processed_transactions' THEN u.metric_value END), 2) AS avg_monthly_processed_transactions,
        COUNT(DISTINCT u.metric_name) AS usage_metric_types_present
    FROM core.usage_metrics AS u
    JOIN core.contracts AS c
        ON c.contract_id = u.contract_id
    GROUP BY c.opportunity_id;
    """,
    f"""
    CREATE OR REPLACE VIEW {SEMANTIC_SCHEMA_NAME}.vw_deal_summary AS
    SELECT
        o.opportunity_id,
        o.opportunity_external_id,
        o.account_id,
        a.account_external_id,
        a.account_name,
        a.customer_status,
        a.industry,
        a.country_code,
        a.employee_band,
        a.annual_revenue_band,
        o.segment,
        o.sales_region,
        o.lifecycle_type AS customer_lifecycle_type,
        o.stage_name,
        o.outcome,
        CASE WHEN o.outcome = 'won' THEN 1 ELSE 0 END AS win_flag,
        CASE WHEN o.outcome = 'lost' THEN 1 ELSE 0 END AS loss_flag,
        o.created_date,
        o.close_date,
        o.expected_start_date,
        DATE_DIFF('day', o.created_date, o.close_date) AS sales_cycle_days,
        o.contract_length_months AS quoted_term_months,
        lp.pricing_term_months,
        CASE
            WHEN lp.pricing_term_months IS NOT NULL THEN lp.pricing_term_months
            ELSE o.contract_length_months
        END AS term_months_for_analysis,
        o.estimated_users,
        o.annual_transaction_estimate,
        o.implementation_complexity,
        o.support_tier_requested,
        o.competitor_pressure_score,
        pr.line_item_count,
        pr.commercial_product_count,
        pr.product_family_count,
        pr.primary_product_family,
        pr.primary_product_name,
        pr.product_family_list,
        pr.product_name_list,
        pr.bundle_flag,
        pr.transaction_component_flag,
        pr.services_included_flag,
        pr.support_included_flag,
        pr.line_annualized_amount,
        pr.line_implementation_fee,
        pr.total_committed_transaction_volume,
        cr.competitor_count,
        COALESCE(cr.competitor_present_flag, FALSE) AS competitor_present_flag,
        cr.primary_competitor_name,
        cr.primary_competitor_strength,
        cr.primary_competitor_price_positioning,
        cr.competitor_name_list,
        lp.snapshot_count AS pricing_snapshot_count,
        lp.selected_snapshot_version,
        lp.selected_snapshot_date,
        lp.selected_pricing_stage,
        COALESCE(lp.final_snapshot_present_flag, FALSE) AS final_snapshot_present_flag,
        COALESCE(lp.mature_pricing_flag, FALSE) AS mature_pricing_flag,
        lp.latest_pricing_total_contract_value,
        o.total_quote_amount AS header_quote_amount,
        CASE
            WHEN lp.latest_pricing_total_contract_value IS NOT NULL THEN lp.latest_pricing_total_contract_value
            ELSE o.total_quote_amount
        END AS total_contract_value,
        CASE
            WHEN lp.latest_pricing_total_contract_value IS NOT NULL THEN 'pricing_snapshot'
            WHEN o.total_quote_amount IS NOT NULL THEN 'opportunity_header'
            ELSE 'missing'
        END AS total_contract_value_source,
        lp.latest_annual_subscription_fee,
        lp.latest_support_fee,
        CASE
            WHEN lp.latest_annual_subscription_fee IS NOT NULL OR lp.latest_support_fee IS NOT NULL
            THEN ROUND(COALESCE(lp.latest_annual_subscription_fee, 0) + COALESCE(lp.latest_support_fee, 0), 2)
            ELSE NULL
        END AS annual_recurring_revenue,
        lp.latest_pricing_implementation_fee,
        CASE
            WHEN lp.latest_pricing_implementation_fee IS NOT NULL THEN lp.latest_pricing_implementation_fee
            WHEN pr.line_implementation_fee > 0 THEN pr.line_implementation_fee
            ELSE NULL
        END AS implementation_fee,
        lp.latest_transaction_fee_per_unit,
        lp.effective_discount_pct,
        lp.pricing_detail_completeness_pct,
        cbo.contract_count,
        COALESCE(cbo.contract_present_flag, FALSE) AS contract_present_flag,
        cbo.custom_terms_flag,
        cbo.term_detail_completeness_pct,
        cbo.avg_price_escalator_pct,
        cbo.avg_renewal_uplift_pct,
        w.primary_loss_reason,
        w.primary_win_reason,
        w.loss_reason_detail,
        w.decision_process_notes,
        w.champion_strength,
        w.procurement_friction_flag,
        w.competitor_capture_completeness,
        w.record_completeness_score,
        CASE
            WHEN (
                CASE
                    WHEN lp.latest_pricing_total_contract_value IS NOT NULL THEN lp.latest_pricing_total_contract_value
                    ELSE o.total_quote_amount
                END
            ) < 100000 THEN 'under_100k'
            WHEN (
                CASE
                    WHEN lp.latest_pricing_total_contract_value IS NOT NULL THEN lp.latest_pricing_total_contract_value
                    ELSE o.total_quote_amount
                END
            ) < 250000 THEN '100k_250k'
            WHEN (
                CASE
                    WHEN lp.latest_pricing_total_contract_value IS NOT NULL THEN lp.latest_pricing_total_contract_value
                    ELSE o.total_quote_amount
                END
            ) < 500000 THEN '250k_500k'
            WHEN (
                CASE
                    WHEN lp.latest_pricing_total_contract_value IS NOT NULL THEN lp.latest_pricing_total_contract_value
                    ELSE o.total_quote_amount
                END
            ) < 1000000 THEN '500k_1m'
            WHEN (
                CASE
                    WHEN lp.latest_pricing_total_contract_value IS NOT NULL THEN lp.latest_pricing_total_contract_value
                    ELSE o.total_quote_amount
                END
            ) IS NOT NULL THEN '1m_plus'
            ELSE NULL
        END AS deal_size_band,
        CASE
            WHEN lp.effective_discount_pct < 5 THEN 'under_5'
            WHEN lp.effective_discount_pct < 10 THEN '5_10'
            WHEN lp.effective_discount_pct < 15 THEN '10_15'
            WHEN lp.effective_discount_pct < 20 THEN '15_20'
            WHEN lp.effective_discount_pct IS NOT NULL THEN '20_plus'
            ELSE NULL
        END AS discount_band,
        CASE
            WHEN (
                CASE
                    WHEN lp.latest_pricing_total_contract_value IS NOT NULL THEN lp.latest_pricing_total_contract_value
                    ELSE o.total_quote_amount
                END
            ) IS NOT NULL
             AND (
                CASE
                    WHEN lp.pricing_term_months IS NOT NULL THEN lp.pricing_term_months
                    ELSE o.contract_length_months
                END
            ) IS NOT NULL
             AND (
                CASE
                    WHEN lp.pricing_term_months IS NOT NULL THEN lp.pricing_term_months
                    ELSE o.contract_length_months
                END
            ) > 0
            THEN ROUND((
                CASE
                    WHEN lp.latest_pricing_total_contract_value IS NOT NULL THEN lp.latest_pricing_total_contract_value
                    ELSE o.total_quote_amount
                END
            ) / ((
                CASE
                    WHEN lp.pricing_term_months IS NOT NULL THEN lp.pricing_term_months
                    ELSE o.contract_length_months
                END
            ) / 12.0), 2)
            ELSE NULL
        END AS annualized_contract_value,
        CASE
            WHEN o.estimated_users IS NOT NULL
             AND o.estimated_users > 0
             AND (lp.latest_annual_subscription_fee IS NOT NULL OR lp.latest_support_fee IS NOT NULL)
            THEN ROUND((COALESCE(lp.latest_annual_subscription_fee, 0) + COALESCE(lp.latest_support_fee, 0)) / o.estimated_users, 2)
            ELSE NULL
        END AS price_per_user,
        CASE
            WHEN o.annual_transaction_estimate IS NOT NULL
             AND o.annual_transaction_estimate > 0
             AND (lp.latest_annual_subscription_fee IS NOT NULL OR lp.latest_support_fee IS NOT NULL)
            THEN ROUND((COALESCE(lp.latest_annual_subscription_fee, 0) + COALESCE(lp.latest_support_fee, 0)) / (o.annual_transaction_estimate / 1000.0), 2)
            ELSE NULL
        END AS price_per_1000_transactions,
        CASE
            WHEN o.outcome = 'won'
             AND COALESCE(lp.mature_pricing_flag, FALSE)
             AND COALESCE(w.record_completeness_score, 0) >= 0.85
             AND COALESCE(cbo.contract_present_flag, FALSE)
            THEN 'high'
            WHEN COALESCE(lp.pricing_detail_completeness_pct, 0) >= 0.50
              OR COALESCE(w.record_completeness_score, 0) >= 0.55
            THEN 'medium'
            ELSE 'low'
        END AS data_reliability_tier
    FROM core.opportunities AS o
    JOIN core.accounts AS a
        ON a.account_id = o.account_id
    LEFT JOIN {SEMANTIC_SCHEMA_NAME}.vw_helper_product_rollup AS pr
        ON pr.opportunity_id = o.opportunity_id
    LEFT JOIN {SEMANTIC_SCHEMA_NAME}.vw_helper_competitor_rollup AS cr
        ON cr.opportunity_id = o.opportunity_id
    LEFT JOIN {SEMANTIC_SCHEMA_NAME}.vw_helper_latest_pricing AS lp
        ON lp.opportunity_id = o.opportunity_id
    LEFT JOIN {SEMANTIC_SCHEMA_NAME}.vw_helper_contract_by_opportunity AS cbo
        ON cbo.opportunity_id = o.opportunity_id
    LEFT JOIN core.win_loss_details AS w
        ON w.opportunity_id = o.opportunity_id;
    """,
    f"""
    CREATE OR REPLACE VIEW {SEMANTIC_SCHEMA_NAME}.vw_pricing_inputs AS
    SELECT
        ds.opportunity_id,
        ds.opportunity_external_id,
        ds.account_id,
        ds.account_name,
        ds.segment,
        ds.sales_region,
        ds.industry,
        ds.customer_status,
        ds.customer_lifecycle_type,
        ds.outcome,
        ds.win_flag,
        ds.loss_flag,
        ds.term_months_for_analysis AS term_months,
        ds.quoted_term_months,
        ds.pricing_term_months,
        ds.estimated_users,
        ds.annual_transaction_estimate,
        ds.implementation_complexity,
        ds.support_tier_requested,
        ds.primary_product_family,
        ds.primary_product_name,
        ds.product_family_list,
        ds.bundle_flag,
        ds.transaction_component_flag,
        ds.commercial_product_count,
        ds.competitor_present_flag,
        ds.competitor_count,
        ds.primary_competitor_name,
        ds.primary_competitor_price_positioning,
        ds.competitor_pressure_score,
        ds.total_contract_value,
        ds.annual_recurring_revenue,
        ds.annualized_contract_value,
        ds.implementation_fee,
        ds.latest_transaction_fee_per_unit AS transaction_fee_per_unit,
        ds.effective_discount_pct,
        ds.price_per_user,
        ds.price_per_1000_transactions,
        ds.custom_terms_flag,
        ds.mature_pricing_flag,
        ds.pricing_detail_completeness_pct,
        ds.term_detail_completeness_pct,
        ds.data_reliability_tier,
        CASE
            WHEN ds.outcome = 'won'
             AND ds.mature_pricing_flag
             AND ds.total_contract_value IS NOT NULL
             AND ds.effective_discount_pct IS NOT NULL
             AND ds.term_months_for_analysis IS NOT NULL
             AND (ds.estimated_users IS NOT NULL OR ds.annual_transaction_estimate IS NOT NULL)
            THEN TRUE
            ELSE FALSE
        END AS pricing_benchmark_ready_flag,
        CASE
            WHEN ds.outcome <> 'won' THEN 'non_won_outcome'
            WHEN NOT ds.mature_pricing_flag THEN 'pricing_not_mature'
            WHEN ds.total_contract_value IS NULL THEN 'missing_total_contract_value'
            WHEN ds.effective_discount_pct IS NULL THEN 'missing_discount'
            WHEN ds.term_months_for_analysis IS NULL THEN 'missing_term'
            WHEN ds.estimated_users IS NULL AND ds.annual_transaction_estimate IS NULL THEN 'missing_volume_driver'
            ELSE NULL
        END AS benchmark_exclusion_reason
    FROM {SEMANTIC_SCHEMA_NAME}.vw_deal_summary AS ds;
    """,
    f"""
    CREATE OR REPLACE VIEW {SEMANTIC_SCHEMA_NAME}.vw_win_loss_analysis AS
    SELECT
        ds.opportunity_id,
        ds.opportunity_external_id,
        ds.account_id,
        ds.account_name,
        ds.segment,
        ds.sales_region,
        ds.customer_lifecycle_type,
        ds.outcome,
        ds.win_flag,
        ds.loss_flag,
        ds.primary_loss_reason,
        ds.primary_win_reason,
        ds.loss_reason_detail,
        ds.decision_process_notes,
        ds.champion_strength,
        ds.procurement_friction_flag,
        ds.competitor_capture_completeness,
        ds.record_completeness_score,
        ds.competitor_present_flag,
        ds.competitor_count,
        ds.primary_competitor_name,
        ds.primary_competitor_strength,
        ds.primary_competitor_price_positioning,
        ds.competitor_pressure_score,
        ds.pricing_snapshot_count,
        ds.final_snapshot_present_flag,
        ds.mature_pricing_flag,
        ds.pricing_detail_completeness_pct,
        ds.contract_present_flag,
        ds.term_detail_completeness_pct,
        CASE
            WHEN ds.outcome = 'lost' AND COALESCE(ds.pricing_snapshot_count, 0) < 2 THEN TRUE
            ELSE FALSE
        END AS early_loss_flag,
        CASE
            WHEN ds.outcome = 'lost' AND ds.primary_loss_reason IS NULL THEN TRUE
            ELSE FALSE
        END AS missing_loss_reason_flag,
        CASE
            WHEN ds.outcome = 'lost'
             AND (
                ds.primary_loss_reason IS NULL
                OR ds.loss_reason_detail IS NULL
                OR ds.champion_strength = 'unknown'
                OR ds.competitor_capture_completeness = 'low'
             )
            THEN TRUE
            ELSE FALSE
        END AS ambiguous_loss_capture_flag,
        ds.data_reliability_tier
    FROM {SEMANTIC_SCHEMA_NAME}.vw_deal_summary AS ds;
    """,
    f"""
    CREATE OR REPLACE VIEW {SEMANTIC_SCHEMA_NAME}.vw_contract_terms_summary AS
    SELECT
        cs.contract_id,
        cs.contract_external_id,
        cs.opportunity_id,
        cs.account_id,
        a.account_name,
        o.segment,
        o.sales_region,
        o.lifecycle_type AS customer_lifecycle_type,
        c.contract_status,
        c.signature_date,
        c.start_date,
        c.end_date,
        c.billing_frequency,
        c.auto_renewal,
        c.renewal_notice_days,
        cs.term_row_count,
        cs.contract_duration_months,
        CONCAT(cs.term_row_count, ' terms / ', cs.contract_duration_months, ' months') AS term_structure_pattern,
        cs.first_term_payment_terms_days,
        cs.first_term_overage_policy_type,
        cs.first_term_volume_commitment_type,
        cs.first_term_support_tier,
        cs.first_year_subscription_fee,
        cs.first_year_support_fee,
        cs.first_year_arr,
        cs.avg_annual_subscription_fee,
        cs.avg_annual_recurring_value,
        cs.total_implementation_fee,
        cs.modeled_total_contract_value,
        cs.annualized_contract_value,
        cs.avg_price_escalator_pct,
        cs.avg_renewal_uplift_pct,
        cs.avg_payment_terms_days,
        cs.max_price_hold_months,
        cs.total_committed_transaction_volume,
        cs.transaction_component_flag,
        cs.custom_terms_flag,
        cs.termination_for_convenience_flag,
        cs.term_detail_completeness_pct,
        CASE
            WHEN cs.term_detail_completeness_pct >= 0.85 THEN 'high'
            WHEN cs.term_detail_completeness_pct >= 0.60 THEN 'medium'
            ELSE 'low'
        END AS term_data_reliability_tier
    FROM {SEMANTIC_SCHEMA_NAME}.vw_helper_contract_summary AS cs
    JOIN core.contracts AS c
        ON c.contract_id = cs.contract_id
    JOIN core.opportunities AS o
        ON o.opportunity_id = cs.opportunity_id
    JOIN core.accounts AS a
        ON a.account_id = cs.account_id;
    """,
    f"""
    CREATE OR REPLACE VIEW {SEMANTIC_SCHEMA_NAME}.vw_visualization_facts AS
    SELECT
        ds.opportunity_id,
        ds.opportunity_external_id,
        ds.account_id,
        ds.account_name,
        ds.segment,
        ds.sales_region,
        ds.industry,
        ds.customer_status,
        ds.customer_lifecycle_type,
        ds.outcome,
        ds.win_flag,
        ds.loss_flag,
        ds.stage_name,
        ds.created_date,
        ds.close_date,
        ds.sales_cycle_days,
        ds.term_months_for_analysis AS term_months,
        ds.implementation_complexity,
        ds.support_tier_requested,
        ds.primary_product_family,
        ds.primary_product_name,
        ds.product_family_list,
        ds.bundle_flag,
        ds.transaction_component_flag,
        ds.competitor_present_flag,
        ds.competitor_count,
        ds.primary_competitor_name,
        ds.competitor_pressure_score,
        ds.custom_terms_flag,
        ds.mature_pricing_flag,
        ds.data_reliability_tier,
        ds.deal_size_band,
        ds.discount_band,
        ds.estimated_users,
        ds.annual_transaction_estimate,
        ds.total_contract_value,
        ds.annual_recurring_revenue,
        ds.annualized_contract_value,
        ds.implementation_fee,
        ds.effective_discount_pct,
        ds.price_per_user,
        ds.price_per_1000_transactions,
        ds.pricing_detail_completeness_pct,
        ds.term_detail_completeness_pct,
        ds.record_completeness_score,
        u.avg_monthly_active_users,
        u.avg_monthly_processed_transactions,
        u.usage_metric_types_present
    FROM {SEMANTIC_SCHEMA_NAME}.vw_deal_summary AS ds
    LEFT JOIN {SEMANTIC_SCHEMA_NAME}.vw_helper_usage_by_opportunity AS u
        ON u.opportunity_id = ds.opportunity_id;
    """,
)


def iter_semantic_statements() -> Iterable[str]:
    return SEMANTIC_DDL_STATEMENTS


def initialize_semantic_views(connection) -> None:
    for statement in iter_semantic_statements():
        connection.execute(statement)


def default_database_path(project_root: Path | None = None) -> Path:
    root = project_root or Path(__file__).resolve().parents[2]
    return root / "data" / "pricing_foundation.duckdb"
