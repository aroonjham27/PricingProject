-- Example governed queries for future safe-SQL workflows.
-- These queries use only semantic views.

-- Visualization-safe examples

-- 1. Total contract value by segment and region.
SELECT
    segment,
    sales_region,
    SUM(total_contract_value) AS total_contract_value,
    AVG(total_contract_value) AS avg_total_contract_value,
    COUNT(*) AS deal_count
FROM semantic.vw_visualization_facts
WHERE total_contract_value IS NOT NULL
GROUP BY segment, sales_region
ORDER BY total_contract_value DESC;

-- 2. Win rate by discount band.
SELECT
    discount_band,
    COUNT(*) AS deal_count,
    AVG(win_flag) AS win_rate
FROM semantic.vw_visualization_facts
WHERE discount_band IS NOT NULL
GROUP BY discount_band
ORDER BY discount_band;

-- 3. Competitor presence impact on win rate and average discount.
SELECT
    competitor_present_flag,
    COUNT(*) AS deal_count,
    AVG(win_flag) AS win_rate,
    AVG(effective_discount_pct) AS avg_discount_pct
FROM semantic.vw_visualization_facts
GROUP BY competitor_present_flag
ORDER BY competitor_present_flag DESC;

-- 4. Implementation complexity versus outcome.
SELECT
    implementation_complexity,
    outcome,
    COUNT(*) AS deal_count,
    AVG(total_contract_value) AS avg_tcv
FROM semantic.vw_visualization_facts
GROUP BY implementation_complexity, outcome
ORDER BY implementation_complexity, outcome;

-- 5. Contract term patterns for won deals.
SELECT
    term_months,
    COUNT(*) AS won_deal_count,
    AVG(total_contract_value) AS avg_tcv,
    AVG(effective_discount_pct) AS avg_discount_pct
FROM semantic.vw_visualization_facts
WHERE outcome = 'won'
  AND term_months IS NOT NULL
GROUP BY term_months
ORDER BY term_months;

-- Pricing-engine examples

-- 6. Benchmark-ready pricing cohort by segment, lifecycle, and bundle.
SELECT
    segment,
    customer_lifecycle_type,
    primary_product_family,
    bundle_flag,
    COUNT(*) AS benchmark_deal_count,
    AVG(total_contract_value) AS avg_tcv,
    AVG(annualized_contract_value) AS avg_acv,
    AVG(effective_discount_pct) AS avg_discount_pct,
    AVG(price_per_user) AS avg_price_per_user,
    AVG(price_per_1000_transactions) AS avg_price_per_1000_transactions
FROM semantic.vw_pricing_inputs
WHERE pricing_benchmark_ready_flag
GROUP BY segment, customer_lifecycle_type, primary_product_family, bundle_flag
ORDER BY benchmark_deal_count DESC, avg_tcv DESC;

-- 7. Discount pressure by competitor and pricing maturity.
SELECT
    primary_competitor_name,
    competitor_pressure_score,
    COUNT(*) AS deal_count,
    AVG(effective_discount_pct) AS avg_discount_pct,
    AVG(win_flag) AS win_rate
FROM semantic.vw_pricing_inputs
WHERE mature_pricing_flag
  AND competitor_present_flag
GROUP BY primary_competitor_name, competitor_pressure_score
ORDER BY deal_count DESC, avg_discount_pct DESC;

-- 8. Renewal versus net new pricing realization.
SELECT
    customer_lifecycle_type,
    COUNT(*) AS deal_count,
    AVG(annualized_contract_value) AS avg_acv,
    AVG(effective_discount_pct) AS avg_discount_pct,
    AVG(price_per_user) AS avg_price_per_user
FROM semantic.vw_pricing_inputs
WHERE pricing_benchmark_ready_flag
GROUP BY customer_lifecycle_type
ORDER BY deal_count DESC;

-- 9. Contract-policy patterns by segment.
SELECT
    segment,
    first_term_overage_policy_type,
    first_term_volume_commitment_type,
    AVG(first_term_payment_terms_days) AS avg_payment_terms_days,
    AVG(avg_renewal_uplift_pct) AS avg_renewal_uplift_pct,
    AVG(max_price_hold_months) AS avg_price_hold_months,
    COUNT(*) AS contract_count
FROM semantic.vw_contract_terms_summary
GROUP BY segment, first_term_overage_policy_type, first_term_volume_commitment_type
ORDER BY contract_count DESC;
