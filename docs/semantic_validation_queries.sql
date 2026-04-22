-- Validation and profiling queries for the governed semantic layer.
-- These should return meaningful results from the canonical seed-loaded database.

-- Required view row counts.
SELECT 'vw_deal_summary' AS view_name, COUNT(*) AS row_count FROM semantic.vw_deal_summary
UNION ALL
SELECT 'vw_pricing_inputs' AS view_name, COUNT(*) AS row_count FROM semantic.vw_pricing_inputs
UNION ALL
SELECT 'vw_win_loss_analysis' AS view_name, COUNT(*) AS row_count FROM semantic.vw_win_loss_analysis
UNION ALL
SELECT 'vw_contract_terms_summary' AS view_name, COUNT(*) AS row_count FROM semantic.vw_contract_terms_summary
UNION ALL
SELECT 'vw_visualization_facts' AS view_name, COUNT(*) AS row_count FROM semantic.vw_visualization_facts;

-- Counts by segment.
SELECT segment, COUNT(*) AS deal_count
FROM semantic.vw_visualization_facts
GROUP BY segment
ORDER BY deal_count DESC;

-- Counts by region.
SELECT sales_region, COUNT(*) AS deal_count
FROM semantic.vw_visualization_facts
GROUP BY sales_region
ORDER BY deal_count DESC;

-- Deal outcomes.
SELECT outcome, COUNT(*) AS deal_count, AVG(pricing_detail_completeness_pct) AS avg_pricing_completeness
FROM semantic.vw_visualization_facts
GROUP BY outcome
ORDER BY outcome;

-- Contract length distribution.
SELECT term_months, COUNT(*) AS deal_count
FROM semantic.vw_visualization_facts
WHERE term_months IS NOT NULL
GROUP BY term_months
ORDER BY term_months;

-- Total contract value distribution bands.
SELECT deal_size_band, COUNT(*) AS deal_count, AVG(total_contract_value) AS avg_tcv
FROM semantic.vw_visualization_facts
WHERE deal_size_band IS NOT NULL
GROUP BY deal_size_band
ORDER BY avg_tcv;

-- Loss reasons and preserved missingness.
SELECT
    COALESCE(primary_loss_reason, 'missing') AS primary_loss_reason,
    COUNT(*) AS lost_deal_count
FROM semantic.vw_win_loss_analysis
WHERE outcome = 'lost'
GROUP BY COALESCE(primary_loss_reason, 'missing')
ORDER BY lost_deal_count DESC;

-- Competitor frequency.
SELECT
    COALESCE(primary_competitor_name, 'none_captured') AS primary_competitor_name,
    COUNT(*) AS deal_count
FROM semantic.vw_visualization_facts
GROUP BY COALESCE(primary_competitor_name, 'none_captured')
ORDER BY deal_count DESC;

-- Won versus lost completeness comparison.
SELECT
    outcome,
    AVG(pricing_detail_completeness_pct) AS avg_pricing_detail_completeness_pct,
    AVG(term_detail_completeness_pct) AS avg_term_detail_completeness_pct,
    AVG(record_completeness_score) AS avg_record_completeness_score
FROM semantic.vw_visualization_facts
GROUP BY outcome
ORDER BY outcome;

-- Benchmark-ready population.
SELECT
    pricing_benchmark_ready_flag,
    COUNT(*) AS deal_count,
    AVG(total_contract_value) AS avg_tcv
FROM semantic.vw_pricing_inputs
GROUP BY pricing_benchmark_ready_flag
ORDER BY pricing_benchmark_ready_flag DESC;
