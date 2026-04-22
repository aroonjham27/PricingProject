# Module 3 Governed Semantic Contract

This module exposes a governed analytic layer in the `semantic` schema on top of the normalized `core` base tables. Future safe-SQL generation and pricing logic should prefer these views over raw-table joins.

## Design Principles

- Base tables remain normalized and close to source-like commercial events.
- Governed views provide denormalized, analysis-ready records with consistent business definitions.
- Missingness in lost deals is preserved where it is analytically meaningful.
- Reliability indicators are exposed explicitly instead of masking incomplete records with aggressive fallback logic.
- Future charting and pricing logic should stay constrained to these views unless there is a documented gap.

## View Catalog

### `semantic.vw_deal_summary`

- Purpose: canonical one-row-per-opportunity surface with commercial context, product rollups, pricing maturity, competitor context, and outcome signals.
- Grain: one row per `opportunity_id`.
- Intended downstream use: core deal analysis, pricing comparisons, lifecycle comparisons, and helper source for narrower governed views.
- Key columns:
  - Identifiers: `opportunity_id`, `opportunity_external_id`, `account_id`, `account_name`
  - Dimensions: `segment`, `sales_region`, `industry`, `customer_lifecycle_type`, `stage_name`, `primary_product_family`, `primary_product_name`
  - Measures: `total_contract_value`, `annual_recurring_revenue`, `annualized_contract_value`, `implementation_fee`
  - Pricing signals: `effective_discount_pct`, `price_per_user`, `price_per_1000_transactions`, `term_months_for_analysis`
  - Quality fields: `mature_pricing_flag`, `pricing_detail_completeness_pct`, `term_detail_completeness_pct`, `data_reliability_tier`
  - Competitive context: `competitor_present_flag`, `competitor_count`, `primary_competitor_name`, `competitor_pressure_score`
- Caveats:
  - `total_contract_value` may come from the latest pricing snapshot or, when missing, the opportunity header. `total_contract_value_source` shows which path was used.
  - Lost deals intentionally retain incomplete pricing, contract, and loss-reason detail.
  - `term_months_for_analysis` prefers priced term detail when available, then falls back to the quoted opportunity term.

### `semantic.vw_pricing_inputs`

- Purpose: benchmark-ready pricing surface for future floor/target/ceiling analysis.
- Grain: one row per `opportunity_id`.
- Intended downstream use: benchmark cohorts, price realization studies, unit-price distributions, pricing recommender inputs.
- Key columns:
  - Core cohorting: `segment`, `sales_region`, `customer_lifecycle_type`, `primary_product_family`, `bundle_flag`, `implementation_complexity`, `support_tier_requested`
  - Benchmark measures: `total_contract_value`, `annual_recurring_revenue`, `annualized_contract_value`, `implementation_fee`, `transaction_fee_per_unit`, `effective_discount_pct`, `price_per_user`, `price_per_1000_transactions`
  - Eligibility: `pricing_benchmark_ready_flag`, `benchmark_exclusion_reason`
  - Reliability: `mature_pricing_flag`, `pricing_detail_completeness_pct`, `term_detail_completeness_pct`, `data_reliability_tier`
- Caveats:
  - `pricing_benchmark_ready_flag` is intentionally conservative and biased toward cleaner won deals.
  - Non-won rows remain present for contrast analysis, but are excluded from benchmark-ready subsets.

### `semantic.vw_win_loss_analysis`

- Purpose: outcome-focused view that emphasizes win/loss reasons, competitive pressure, maturity, and data quality.
- Grain: one row per `opportunity_id`.
- Intended downstream use: win-rate studies, competitor presence analysis, loss-reason analysis, sales-process maturity analysis.
- Key columns:
  - Outcomes: `outcome`, `win_flag`, `loss_flag`
  - Reason capture: `primary_loss_reason`, `primary_win_reason`, `loss_reason_detail`, `decision_process_notes`
  - Competition: `competitor_present_flag`, `competitor_count`, `primary_competitor_name`, `primary_competitor_strength`, `primary_competitor_price_positioning`
  - Quality and maturity: `pricing_snapshot_count`, `final_snapshot_present_flag`, `mature_pricing_flag`, `pricing_detail_completeness_pct`, `term_detail_completeness_pct`, `record_completeness_score`
  - Reliability flags: `early_loss_flag`, `missing_loss_reason_flag`, `ambiguous_loss_capture_flag`, `data_reliability_tier`
- Caveats:
  - Ambiguity is preserved rather than normalized away. Missing reason detail on lost deals is a feature of the dataset, not a defect.
  - `early_loss_flag` helps distinguish immature losses from later-stage competitive or pricing losses.

### `semantic.vw_contract_terms_summary`

- Purpose: contract-level governed surface for structured term analysis across signed or active contracts.
- Grain: one row per `contract_id`.
- Intended downstream use: contracted term benchmarking, renewal structure analysis, payment/overage policy analysis, custom-terms analysis.
- Key columns:
  - Contract descriptors: `contract_status`, `billing_frequency`, `auto_renewal`, `renewal_notice_days`
  - Term structure: `term_row_count`, `contract_duration_months`, `term_structure_pattern`
  - Policy fields: `first_term_payment_terms_days`, `first_term_overage_policy_type`, `first_term_volume_commitment_type`, `max_price_hold_months`, `termination_for_convenience_flag`
  - Economics: `first_year_arr`, `avg_annual_recurring_value`, `total_implementation_fee`, `modeled_total_contract_value`, `annualized_contract_value`
  - Reliability: `term_detail_completeness_pct`, `term_data_reliability_tier`
- Caveats:
  - This view only covers contracted deals. Unwon deals stay outside this surface by design.
  - `custom_terms_flag` is a governed analytical indicator, not a legal interpretation.

### `semantic.vw_visualization_facts`

- Purpose: broad governed fact surface optimized for future safe-SQL charting and dashboard-style slicing.
- Grain: one row per `opportunity_id`.
- Intended downstream use: most visualization queries, including win rate by discount band, TCV by segment/region, and implementation complexity vs outcome.
- Key columns:
  - Common dimensions: `segment`, `sales_region`, `industry`, `customer_status`, `customer_lifecycle_type`, `stage_name`, `primary_product_family`, `primary_competitor_name`, `deal_size_band`, `discount_band`
  - Common measures: `total_contract_value`, `annual_recurring_revenue`, `annualized_contract_value`, `implementation_fee`, `effective_discount_pct`
  - Usage context: `avg_monthly_active_users`, `avg_monthly_processed_transactions`
  - Quality context: `mature_pricing_flag`, `pricing_detail_completeness_pct`, `term_detail_completeness_pct`, `record_completeness_score`, `data_reliability_tier`
- Caveats:
  - This is intentionally denormalized for analytic convenience, but it does not erase incomplete lost-deal data.
  - Use `vw_pricing_inputs` rather than this view when benchmark readiness matters.

## Allowed Measures And Dimensions

### Preferred dimensions for safe SQL

- `segment`
- `sales_region`
- `industry`
- `customer_status`
- `customer_lifecycle_type`
- `stage_name`
- `primary_product_family`
- `primary_product_name`
- `bundle_flag`
- `implementation_complexity`
- `support_tier_requested`
- `competitor_present_flag`
- `primary_competitor_name`
- `deal_size_band`
- `discount_band`
- `data_reliability_tier`

### Preferred measures for safe SQL

- `COUNT(*)`
- `SUM(total_contract_value)`
- `AVG(total_contract_value)`
- `AVG(annual_recurring_revenue)`
- `AVG(annualized_contract_value)`
- `AVG(effective_discount_pct)`
- `AVG(price_per_user)`
- `AVG(price_per_1000_transactions)`
- `AVG(pricing_detail_completeness_pct)`
- `AVG(term_detail_completeness_pct)`
- `SUM(win_flag)` and `AVG(win_flag)` for win counts and win rates

## Benchmark-Strong Vs Lower-Trust Columns

### Strong enough for pricing benchmark cohorts

- `segment`
- `sales_region`
- `customer_lifecycle_type`
- `primary_product_family`
- `bundle_flag`
- `implementation_complexity`
- `support_tier_requested`
- `term_months`
- `total_contract_value`
- `annualized_contract_value`
- `effective_discount_pct`
- `price_per_user`
- `price_per_1000_transactions`
- `pricing_benchmark_ready_flag`

### Lower-trust or context-sensitive columns

- `loss_reason_detail`
- `decision_process_notes`
- `primary_loss_reason`
- `competitor_capture_completeness`
- `record_completeness_score`
- `total_contract_value` where `total_contract_value_source = 'opportunity_header'`
- Any lost-deal pricing fields with low completeness or `mature_pricing_flag = false`

## Reliability Guidance

- Prefer `data_reliability_tier IN ('high', 'medium')` for production-grade benchmark inputs.
- Expect more missingness on lost deals, especially in pricing and contract-related fields.
- Use `early_loss_flag`, `ambiguous_loss_capture_flag`, `pricing_detail_completeness_pct`, and `term_detail_completeness_pct` when interpreting outcome and benchmark analyses.
