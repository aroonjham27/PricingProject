-- Example 1: Visualization workflow support
-- Quarterly win rate by segment and region.
SELECT
    DATE_TRUNC('quarter', close_date) AS close_quarter,
    segment,
    sales_region,
    COUNT(*) AS opportunity_count,
    SUM(CASE WHEN outcome = 'won' THEN 1 ELSE 0 END) AS won_count,
    ROUND(
        SUM(CASE WHEN outcome = 'won' THEN 1 ELSE 0 END) * 1.0 / NULLIF(COUNT(*), 0),
        4
    ) AS win_rate
FROM core.opportunities
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;

-- Example 2: Pricing workflow support
-- Historical price positioning for won opportunities by support tier and term length.
SELECT
    o.support_tier_requested,
    p.contract_length_months,
    ROUND(AVG(p.discount_pct), 2) AS avg_discount_pct,
    ROUND(AVG(p.annual_subscription_fee), 2) AS avg_annual_subscription_fee,
    COUNT(*) AS snapshot_count
FROM core.price_snapshots AS p
JOIN core.opportunities AS o
    ON o.opportunity_id = p.opportunity_id
WHERE o.outcome = 'won'
  AND p.pricing_stage = 'final'
GROUP BY 1, 2
ORDER BY 1, 2;

-- Example 3: Competitive loss analysis
SELECT
    c.competitor_name,
    w.primary_loss_reason,
    COUNT(*) AS lost_opportunities
FROM core.win_loss_details AS w
JOIN core.opportunity_competitors AS oc
    ON oc.opportunity_id = w.opportunity_id
JOIN core.competitors AS c
    ON c.competitor_id = oc.competitor_id
WHERE w.outcome = 'lost'
  AND oc.is_primary_competitor = TRUE
GROUP BY 1, 2
ORDER BY lost_opportunities DESC, 1, 2;

-- Example 4: Contract economics by term year
SELECT
    ct.term_sequence,
    ct.support_tier,
    ROUND(AVG(ct.annual_subscription_fee), 2) AS avg_subscription_fee,
    ROUND(AVG(ct.transaction_fee_per_unit), 4) AS avg_transaction_fee_per_unit,
    ROUND(AVG(ct.price_escalator_pct), 2) AS avg_escalator_pct
FROM core.contract_terms AS ct
GROUP BY 1, 2
ORDER BY 1, 2;

-- Example 5: Usage-informed pricing features for renewals and expansions
SELECT
    o.lifecycle_type,
    u.metric_name,
    ROUND(AVG(u.metric_value), 2) AS avg_metric_value,
    ROUND(AVG(p.annual_subscription_fee), 2) AS avg_annual_subscription_fee
FROM core.usage_metrics AS u
JOIN core.contracts AS c
    ON c.contract_id = u.contract_id
JOIN core.opportunities AS o
    ON o.opportunity_id = c.opportunity_id
JOIN core.price_snapshots AS p
    ON p.opportunity_id = o.opportunity_id
   AND p.pricing_stage = 'final'
WHERE o.lifecycle_type IN ('renewal', 'expansion')
GROUP BY 1, 2
ORDER BY 1, 2;
