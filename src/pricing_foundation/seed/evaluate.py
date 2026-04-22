from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from decimal import Decimal
import json
from typing import Any

import duckdb

from .io import load_seed_directory


@dataclass(frozen=True)
class CheckResult:
    check_id: str
    category: str
    severity: str
    passed: bool
    observed: Any
    threshold: str
    message: str


@dataclass(frozen=True)
class EvaluationThresholds:
    expected_account_count: int
    target_win_rate: float = 0.40
    win_rate_tolerance: float = 0.03
    min_noncritical_pass_rate: float = 0.85
    renewal_win_rate_min: float = 0.90
    renewal_win_rate_max: float = 0.99
    net_new_win_rate_min: float = 0.12
    net_new_win_rate_max: float = 0.20
    smb_custom_term_share_min: float = 0.20
    smb_custom_term_share_max: float = 0.35
    enterprise_custom_term_share_min: float = 0.70
    enterprise_custom_term_share_max: float = 0.90
    enterprise_smb_custom_term_gap_min: float = 0.35

    @property
    def min_opportunities(self) -> int:
        return int(self.expected_account_count * 1.7)

    @property
    def max_opportunities(self) -> int:
        return int(self.expected_account_count * 3.0)


@dataclass
class EvaluationReport:
    status: str
    summary: dict[str, Any]
    checks: list[CheckResult]
    profiles: dict[str, Any]
    samples: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "summary": self.summary,
            "checks": [asdict(check) for check in self.checks],
            "profiles": self.profiles,
            "samples": self.samples,
        }


def query_records(connection, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
    cursor = connection.execute(sql, params or [])
    columns = [column[0] for column in cursor.description]
    records: list[dict[str, Any]] = []
    for row in cursor.fetchall():
        normalized = []
        for value in row:
            if isinstance(value, Decimal):
                normalized.append(float(value))
            else:
                normalized.append(value)
        records.append(dict(zip(columns, normalized, strict=False)))
    return records


def query_scalar(connection, sql: str) -> Any:
    value = connection.execute(sql).fetchone()[0]
    return float(value) if isinstance(value, Decimal) else value


def add_check(
    checks: list[CheckResult],
    check_id: str,
    category: str,
    severity: str,
    passed: bool,
    observed: Any,
    threshold: str,
    message: str,
) -> None:
    checks.append(
        CheckResult(
            check_id=check_id,
            category=category,
            severity=severity,
            passed=passed,
            observed=observed,
            threshold=threshold,
            message=message,
        )
    )


def format_markdown_table(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "_No rows returned._"
    headers = list(rows[0].keys())
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(header, "")) for header in headers) + " |")
    return "\n".join(lines)


def evaluate_dataset_directory(dataset_dir: Path) -> EvaluationReport:
    dataset_dir = dataset_dir.resolve()
    manifest_path = dataset_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    thresholds = EvaluationThresholds(expected_account_count=manifest.get("account_count", 1000))

    connection = duckdb.connect(":memory:")
    try:
        try:
            load_seed_directory(connection, dataset_dir)
        except Exception as exc:  # pragma: no cover - exercised through pipeline tests
            return EvaluationReport(
                status="fail",
                summary={
                    "dataset_dir": str(dataset_dir),
                    "manifest": manifest,
                    "critical_passed": False,
                    "noncritical_pass_rate": 0.0,
                    "required_noncritical_pass_rate": thresholds.min_noncritical_pass_rate,
                    "load_error": str(exc),
                },
                checks=[
                    CheckResult(
                        check_id="dataset_loadable",
                        category="structural_integrity",
                        severity="critical",
                        passed=False,
                        observed=str(exc),
                        threshold="candidate dataset loads into DuckDB without constraint or parsing errors",
                        message="The candidate dataset must load successfully before realism evaluation can proceed.",
                    )
                ],
                profiles={},
                samples={},
            )
        return evaluate_loaded_dataset(connection, thresholds=thresholds, manifest=manifest, dataset_dir=dataset_dir)
    finally:
        connection.close()


def evaluate_loaded_dataset(
    connection,
    thresholds: EvaluationThresholds,
    manifest: dict[str, Any],
    dataset_dir: Path | None = None,
) -> EvaluationReport:
    checks: list[CheckResult] = []

    account_count = query_scalar(connection, "SELECT COUNT(*) FROM core.accounts")
    opportunity_count = query_scalar(connection, "SELECT COUNT(*) FROM core.opportunities")
    line_item_count = query_scalar(connection, "SELECT COUNT(*) FROM core.opportunity_line_items")
    won_count = query_scalar(connection, "SELECT COUNT(*) FROM core.opportunities WHERE outcome = 'won'")
    lost_count = query_scalar(connection, "SELECT COUNT(*) FROM core.opportunities WHERE outcome = 'lost'")
    win_rate = round(won_count / max(opportunity_count, 1), 4)

    add_check(
        checks,
        "accounts_exact_count",
        "structural_integrity",
        "critical",
        account_count == thresholds.expected_account_count,
        account_count,
        f"exactly {thresholds.expected_account_count}",
        "Account count must match the required canonical volume.",
    )
    add_check(
        checks,
        "opportunity_count_range",
        "structural_integrity",
        "critical",
        thresholds.min_opportunities <= opportunity_count <= thresholds.max_opportunities,
        opportunity_count,
        f"between {thresholds.min_opportunities} and {thresholds.max_opportunities}",
        "Opportunity volume should be rich enough for analytics but still lightweight.",
    )
    add_check(
        checks,
        "line_item_density",
        "structural_integrity",
        "critical",
        line_item_count > opportunity_count * 1.6,
        line_item_count,
        f"> {int(opportunity_count * 1.6)}",
        "Opportunity line items should show multi-product deal structure.",
    )
    add_check(
        checks,
        "win_rate_band",
        "distribution_realism",
        "critical",
        abs(win_rate - thresholds.target_win_rate) <= thresholds.win_rate_tolerance,
        win_rate,
        f"{thresholds.target_win_rate - thresholds.win_rate_tolerance:.2f} to {thresholds.target_win_rate + thresholds.win_rate_tolerance:.2f}",
        "Won/lost mix should stay near the requested 40/60 target.",
    )

    orphan_checks = {
        "orphan_opportunities": """
            SELECT COUNT(*) FROM core.opportunities o
            LEFT JOIN core.accounts a ON a.account_id = o.account_id
            WHERE a.account_id IS NULL
        """,
        "orphan_line_items": """
            SELECT COUNT(*) FROM core.opportunity_line_items li
            LEFT JOIN core.opportunities o ON o.opportunity_id = li.opportunity_id
            LEFT JOIN core.products p ON p.product_id = li.product_id
            WHERE o.opportunity_id IS NULL OR p.product_id IS NULL
        """,
        "orphan_contracts": """
            SELECT COUNT(*) FROM core.contracts c
            LEFT JOIN core.opportunities o ON o.opportunity_id = c.opportunity_id
            LEFT JOIN core.accounts a ON a.account_id = c.account_id
            WHERE o.opportunity_id IS NULL OR a.account_id IS NULL
        """,
        "orphan_usage_metrics": """
            SELECT COUNT(*) FROM core.usage_metrics u
            LEFT JOIN core.accounts a ON a.account_id = u.account_id
            LEFT JOIN core.products p ON p.product_id = u.product_id
            WHERE a.account_id IS NULL OR p.product_id IS NULL
        """,
    }
    for check_id, sql in orphan_checks.items():
        orphan_count = query_scalar(connection, sql)
        add_check(
            checks,
            check_id,
            "structural_integrity",
            "critical",
            orphan_count == 0,
            orphan_count,
            "0",
            "Foreign key relationships should resolve cleanly after loading.",
        )

    invalid_numeric_count = query_scalar(
        connection,
        """
        SELECT
            SUM(CASE WHEN estimated_users < 0 THEN 1 ELSE 0 END)
          + SUM(CASE WHEN annual_transaction_estimate < 0 THEN 1 ELSE 0 END)
          + SUM(CASE WHEN total_quote_amount < 0 THEN 1 ELSE 0 END)
        FROM core.opportunities
        """,
    )
    invalid_date_count = query_scalar(
        connection,
        """
        SELECT
            (SELECT COUNT(*) FROM core.opportunities WHERE created_date > close_date)
          + (SELECT COUNT(*) FROM core.contracts WHERE start_date > end_date)
          + (
                SELECT COUNT(*)
                FROM core.contract_terms ct
                JOIN core.contracts c ON c.contract_id = ct.contract_id
                WHERE ct.effective_start_date > ct.effective_end_date
                   OR ct.effective_start_date < c.start_date
                   OR ct.effective_end_date > c.end_date
            )
        """,
    )
    add_check(checks, "invalid_numerics", "messiness_without_nonsense", "critical", invalid_numeric_count == 0, invalid_numeric_count, "0", "Numeric fields must remain non-negative and sensible.")
    add_check(checks, "invalid_dates", "messiness_without_nonsense", "critical", invalid_date_count == 0, invalid_date_count, "0", "Commercial and term dates must be ordered logically.")

    won_contract_coverage = query_scalar(
        connection,
        """
        SELECT ROUND(AVG(CASE WHEN c.contract_id IS NOT NULL THEN 1.0 ELSE 0.0 END), 4)
        FROM core.opportunities o
        LEFT JOIN core.contracts c ON c.opportunity_id = o.opportunity_id
        WHERE o.outcome = 'won'
        """,
    )
    lost_contract_coverage = query_scalar(
        connection,
        """
        SELECT ROUND(AVG(CASE WHEN c.contract_id IS NOT NULL THEN 1.0 ELSE 0.0 END), 4)
        FROM core.opportunities o
        LEFT JOIN core.contracts c ON c.opportunity_id = o.opportunity_id
        WHERE o.outcome = 'lost'
        """,
    )
    add_check(checks, "won_contract_coverage", "won_lost_asymmetry", "critical", won_contract_coverage >= 0.90 and lost_contract_coverage == 0.0, {"won": won_contract_coverage, "lost": lost_contract_coverage}, "won >= 0.90 and lost = 0.0", "Won deals should overwhelmingly carry downstream contract detail while lost deals should not.")

    segment_mix = query_records(
        connection,
        """
        SELECT segment, COUNT(*) AS opportunity_count, ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (), 4) AS share
        FROM core.opportunities
        GROUP BY segment
        ORDER BY segment
        """,
    )
    region_mix = query_records(
        connection,
        """
        SELECT sales_region, COUNT(*) AS opportunity_count, ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (), 4) AS share
        FROM core.opportunities
        GROUP BY sales_region
        ORDER BY sales_region
        """,
    )
    segment_plausible = all(0.05 <= row["share"] <= 0.55 for row in segment_mix)
    region_plausible = all(0.05 <= row["share"] <= 0.65 for row in region_mix)
    add_check(checks, "segment_mix_plausible", "distribution_realism", "noncritical", segment_plausible, segment_mix, "each share between 0.05 and 0.55", "Segment distribution should feel plausible rather than concentrated in one bucket.")
    add_check(checks, "region_mix_plausible", "distribution_realism", "noncritical", region_plausible, region_mix, "each share between 0.05 and 0.65", "Region distribution should support cross-region analysis without looking flat or broken.")

    contract_length_distribution = query_records(
        connection,
        """
        SELECT contract_length_months, COUNT(*) AS opportunity_count
        FROM core.opportunities
        WHERE contract_length_months IS NOT NULL
        GROUP BY contract_length_months
        ORDER BY contract_length_months
        """,
    )
    distinct_lengths = len(contract_length_distribution)
    top_length_share = max((row["opportunity_count"] for row in contract_length_distribution), default=0) / max(
        sum(row["opportunity_count"] for row in contract_length_distribution),
        1,
    )
    add_check(checks, "contract_length_distribution", "distribution_realism", "noncritical", distinct_lengths >= 3 and top_length_share < 0.72, {"distinct_lengths": distinct_lengths, "top_share": round(top_length_share, 4)}, ">= 3 populated lengths and no single bucket above 0.72", "Contract length mix should show realistic concentration without collapsing into one term.")

    tcv_distribution = query_records(
        connection,
        """
        WITH priced AS (
            SELECT total_quote_amount
            FROM core.opportunities
            WHERE total_quote_amount IS NOT NULL
        )
        SELECT
            ROUND(AVG(total_quote_amount), 2) AS avg_tcv,
            ROUND(STDDEV_SAMP(total_quote_amount), 2) AS stddev_tcv,
            ROUND(QUANTILE_CONT(total_quote_amount, 0.10), 2) AS p10_tcv,
            ROUND(QUANTILE_CONT(total_quote_amount, 0.50), 2) AS p50_tcv,
            ROUND(QUANTILE_CONT(total_quote_amount, 0.90), 2) AS p90_tcv
        FROM priced
        """,
    )[0]
    tcv_pass = tcv_distribution["stddev_tcv"] > 10000 and tcv_distribution["p90_tcv"] > tcv_distribution["p10_tcv"] * 2.2
    add_check(checks, "tcv_variance", "messiness_without_nonsense", "critical", tcv_pass, tcv_distribution, "stddev > 10000 and p90 > p10 * 2.2", "Contract value distribution should be varied rather than near-uniform.")

    discount_distribution = query_records(
        connection,
        """
        SELECT ROUND(AVG(discount_pct), 2) AS avg_discount, ROUND(STDDEV_SAMP(discount_pct), 2) AS stddev_discount, ROUND(MAX(discount_pct), 2) AS max_discount
        FROM core.price_snapshots
        WHERE discount_pct IS NOT NULL
        """,
    )[0]
    add_check(checks, "discount_distribution", "distribution_realism", "noncritical", 4.0 <= discount_distribution["avg_discount"] <= 22.0 and discount_distribution["stddev_discount"] > 2.0 and discount_distribution["max_discount"] <= 35.0, discount_distribution, "avg 4-22, stddev > 2, max <= 35", "Discount patterns should show healthy spread without looking extreme.")

    competitor_frequency = query_records(
        connection,
        """
        SELECT c.competitor_name, COUNT(*) AS capture_count
        FROM core.opportunity_competitors oc
        JOIN core.competitors c ON c.competitor_id = oc.competitor_id
        GROUP BY c.competitor_name
        ORDER BY capture_count DESC, c.competitor_name
        """,
    )
    competitor_total = sum(row["capture_count"] for row in competitor_frequency)
    competitor_top_share = max((row["capture_count"] for row in competitor_frequency), default=0) / max(competitor_total, 1)
    add_check(checks, "competitor_frequency_shape", "distribution_realism", "noncritical", len(competitor_frequency) >= 4 and competitor_top_share < 0.60, {"distinct_competitors": len(competitor_frequency), "top_share": round(competitor_top_share, 4)}, ">= 4 competitors and top share < 0.60", "Competitor capture should vary, but not collapse to a single rival.")

    loss_reason_distribution = query_records(
        connection,
        """
        SELECT COALESCE(primary_loss_reason, 'missing') AS primary_loss_reason, COUNT(*) AS opportunity_count
        FROM core.win_loss_details
        WHERE outcome = 'lost'
        GROUP BY COALESCE(primary_loss_reason, 'missing')
        ORDER BY opportunity_count DESC, primary_loss_reason
        """,
    )
    loss_reason_total = sum(row["opportunity_count"] for row in loss_reason_distribution)
    loss_reason_top_share = max((row["opportunity_count"] for row in loss_reason_distribution), default=0) / max(loss_reason_total, 1)
    add_check(checks, "loss_reason_variation", "distribution_realism", "noncritical", len(loss_reason_distribution) >= 5 and 0.15 <= loss_reason_top_share <= 0.45, {"distinct_reasons": len(loss_reason_distribution), "top_share": round(loss_reason_top_share, 4)}, ">= 5 represented reasons and top share between 0.15 and 0.45", "Loss reasons should be skewed but not unnaturally balanced or dominated by a single code.")

    size_to_tcv = query_records(
        connection,
        """
        WITH sized AS (
            SELECT
                CASE employee_band
                    WHEN '50-249' THEN 1
                    WHEN '250-999' THEN 2
                    WHEN '1000-4999' THEN 3
                    WHEN '5000+' THEN 4
                END AS size_rank,
                o.total_quote_amount
            FROM core.opportunities o
            JOIN core.accounts a ON a.account_id = o.account_id
            WHERE o.total_quote_amount IS NOT NULL
        )
        SELECT ROUND(CORR(size_rank, total_quote_amount), 4) AS corr_size_tcv FROM sized
        """,
    )[0]
    add_check(checks, "size_to_tcv_correlation", "business_relationship_realism", "critical", 0.25 <= size_to_tcv["corr_size_tcv"] <= 0.93, size_to_tcv["corr_size_tcv"], "between 0.25 and 0.93", "Larger accounts should trend toward higher contract values without becoming perfectly linear.")

    term_to_value = query_records(
        connection,
        """
        WITH grouped AS (
            SELECT
                CASE WHEN contract_length_months >= 36 THEN '36_plus' ELSE '12_24' END AS term_bucket,
                AVG(total_quote_amount) AS avg_tcv,
                AVG(total_quote_amount / NULLIF(contract_length_months / 12.0, 0)) / NULLIF(AVG(estimated_users), 0) AS annualized_price_per_user
            FROM core.opportunities
            WHERE total_quote_amount IS NOT NULL
              AND contract_length_months IS NOT NULL
              AND estimated_users IS NOT NULL
            GROUP BY 1
        )
        SELECT * FROM grouped ORDER BY term_bucket
        """,
    )
    term_map = {row["term_bucket"]: row for row in term_to_value}
    long_term_pass = "36_plus" in term_map and "12_24" in term_map and term_map["36_plus"]["avg_tcv"] > term_map["12_24"]["avg_tcv"] * 1.4 and term_map["36_plus"]["annualized_price_per_user"] <= term_map["12_24"]["annualized_price_per_user"] * 1.15
    add_check(checks, "term_relationships", "business_relationship_realism", "noncritical", long_term_pass, term_to_value, "36+ term avg TCV materially above 12-24 and annualized unit price not materially higher", "Longer terms should generally carry larger TCV and often lower annualized unit pricing.")

    enterprise_complexity = query_records(
        connection,
        """
        SELECT
            segment,
            ROUND(AVG(CASE WHEN implementation_complexity IN ('medium', 'high') THEN 1.0 ELSE 0.0 END), 4) AS complex_share
        FROM core.opportunities
        GROUP BY segment
        ORDER BY segment
        """,
    )
    complexity_map = {row["segment"]: row["complex_share"] for row in enterprise_complexity}
    add_check(checks, "enterprise_complexity_bias", "business_relationship_realism", "noncritical", complexity_map.get("enterprise", 0.0) > complexity_map.get("smb", 0.0) + 0.20, enterprise_complexity, "enterprise complex share > smb by at least 0.20", "Enterprise opportunities should show more implementation complexity than SMB.")

    custom_terms_share = query_records(
        connection,
        """
        WITH custom_terms AS (
            SELECT
                a.segment,
                CASE
                    WHEN ct.payment_terms_days > 30
                      OR ct.overage_policy_type IN ('tiered_overage', 'true_up')
                      OR ct.volume_commitment_type IN ('hard_commit', 'ramp_commit')
                      OR ct.termination_for_convenience_flag = TRUE
                      OR ct.price_hold_months >= 6
                      OR ct.service_level_notes IS NOT NULL
                    THEN 1 ELSE 0 END AS custom_term_flag
            FROM core.contract_terms ct
            JOIN core.contracts c ON c.contract_id = ct.contract_id
            JOIN core.accounts a ON a.account_id = c.account_id
        )
        SELECT segment, ROUND(AVG(custom_term_flag * 1.0), 4) AS custom_term_share
        FROM custom_terms
        GROUP BY segment
        ORDER BY segment
        """,
    )
    custom_map = {row["segment"]: row["custom_term_share"] for row in custom_terms_share}
    smb_custom_term_share = custom_map.get("smb", 0.0)
    enterprise_custom_term_share = custom_map.get("enterprise", 0.0)
    add_check(
        checks,
        "smb_custom_term_share_band",
        "business_relationship_realism",
        "critical",
        thresholds.smb_custom_term_share_min <= smb_custom_term_share <= thresholds.smb_custom_term_share_max,
        smb_custom_term_share,
        f"between {thresholds.smb_custom_term_share_min:.2f} and {thresholds.smb_custom_term_share_max:.2f}",
        "SMB deals should show some custom policy structure, but materially less often than enterprise deals.",
    )
    add_check(
        checks,
        "enterprise_custom_term_share_band",
        "business_relationship_realism",
        "critical",
        thresholds.enterprise_custom_term_share_min <= enterprise_custom_term_share <= thresholds.enterprise_custom_term_share_max,
        enterprise_custom_term_share,
        f"between {thresholds.enterprise_custom_term_share_min:.2f} and {thresholds.enterprise_custom_term_share_max:.2f}",
        "Enterprise deals should frequently show custom policy structure while staying within the configured realism band.",
    )
    add_check(
        checks,
        "enterprise_smb_custom_term_gap",
        "business_relationship_realism",
        "critical",
        enterprise_custom_term_share >= smb_custom_term_share + thresholds.enterprise_smb_custom_term_gap_min,
        {"enterprise": enterprise_custom_term_share, "smb": smb_custom_term_share},
        f"enterprise >= smb + {thresholds.enterprise_smb_custom_term_gap_min:.2f}",
        "Enterprise custom-term incidence should be clearly differentiated from SMB.",
    )

    pressure_effect = query_records(
        connection,
        """
        WITH base AS (
            SELECT
                CASE
                    WHEN competitor_pressure_score < 0.33 THEN 'low'
                    WHEN competitor_pressure_score < 0.66 THEN 'medium'
                    ELSE 'high'
                END AS pressure_bucket,
                outcome,
                total_quote_amount,
                competitor_pressure_score,
                opportunity_id
            FROM core.opportunities
        ),
        observed_discount AS (
            SELECT opportunity_id, MAX(discount_pct) AS observed_discount
            FROM core.price_snapshots
            GROUP BY opportunity_id
        )
        SELECT
            b.pressure_bucket,
            ROUND(AVG(COALESCE(od.observed_discount, 0)), 2) AS avg_final_discount,
            ROUND(AVG(CASE WHEN b.outcome = 'won' THEN 1.0 ELSE 0.0 END), 4) AS win_rate
        FROM base b
        LEFT JOIN observed_discount od ON od.opportunity_id = b.opportunity_id
        GROUP BY b.pressure_bucket
        ORDER BY CASE b.pressure_bucket WHEN 'low' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END
        """,
    )
    pressure_map = {row["pressure_bucket"]: row for row in pressure_effect}
    pressure_discount_pass = pressure_map["high"]["avg_final_discount"] > pressure_map["low"]["avg_final_discount"] + 2.0
    pressure_win_pass = pressure_map["high"]["win_rate"] < pressure_map["low"]["win_rate"] - 0.08
    add_check(checks, "pressure_discount_effect", "business_relationship_realism", "critical", pressure_discount_pass, pressure_effect, "high-pressure avg discount > low-pressure by 2 points", "Competitor pressure should influence discount pressure.")
    add_check(checks, "pressure_outcome_effect", "business_relationship_realism", "critical", pressure_win_pass, pressure_effect, "high-pressure win rate < low-pressure by 0.08", "Competitor pressure should also affect outcomes.")

    lifecycle_comparison = query_records(
        connection,
        """
        SELECT
            lifecycle_type,
            ROUND(AVG(CASE WHEN outcome = 'won' THEN 1.0 ELSE 0.0 END), 4) AS win_rate,
            ROUND(AVG(CASE WHEN implementation_complexity = 'high' THEN 1.0 ELSE 0.0 END), 4) AS high_complexity_share
        FROM core.opportunities
        GROUP BY lifecycle_type
        ORDER BY lifecycle_type
        """,
    )
    lifecycle_map = {row["lifecycle_type"]: row for row in lifecycle_comparison}
    renewal_win_rate = lifecycle_map.get("renewal", {}).get("win_rate", 0.0)
    net_new_win_rate = lifecycle_map.get("net_new", {}).get("win_rate", 0.0)
    expansion_win_rate = lifecycle_map.get("expansion", {}).get("win_rate", 0.0)
    add_check(
        checks,
        "renewal_win_rate_band",
        "business_relationship_realism",
        "critical",
        thresholds.renewal_win_rate_min <= renewal_win_rate <= thresholds.renewal_win_rate_max,
        renewal_win_rate,
        f"between {thresholds.renewal_win_rate_min:.2f} and {thresholds.renewal_win_rate_max:.2f}",
        "Renewal business in this domain is expected to be sticky, but should remain inside the calibrated realism band.",
    )
    add_check(
        checks,
        "net_new_win_rate_band",
        "business_relationship_realism",
        "critical",
        thresholds.net_new_win_rate_min <= net_new_win_rate <= thresholds.net_new_win_rate_max,
        net_new_win_rate,
        f"between {thresholds.net_new_win_rate_min:.2f} and {thresholds.net_new_win_rate_max:.2f}",
        "Net new business should remain materially below renewal while landing in the calibrated target band.",
    )
    add_check(
        checks,
        "expansion_between_net_new_and_renewal",
        "business_relationship_realism",
        "critical",
        net_new_win_rate < expansion_win_rate < renewal_win_rate,
        lifecycle_comparison,
        "net_new win rate < expansion win rate < renewal win rate",
        "Expansion business should sit between net new and renewal on win-rate behavior.",
    )

    lifecycle_discount_comparison = query_records(
        connection,
        """
        WITH observed_discount AS (
            SELECT opportunity_id, MAX(discount_pct) AS observed_discount
            FROM core.price_snapshots
            GROUP BY opportunity_id
        )
        SELECT
            o.lifecycle_type,
            ROUND(AVG(COALESCE(od.observed_discount, 0)), 2) AS avg_observed_discount
        FROM core.opportunities o
        LEFT JOIN observed_discount od ON od.opportunity_id = o.opportunity_id
        GROUP BY o.lifecycle_type
        ORDER BY o.lifecycle_type
        """,
    )
    lifecycle_discount_map = {row["lifecycle_type"]: row["avg_observed_discount"] for row in lifecycle_discount_comparison}
    add_check(
        checks,
        "renewal_discount_control",
        "business_relationship_realism",
        "noncritical",
        lifecycle_discount_map.get("renewal", 999.0) <= lifecycle_discount_map.get("net_new", -999.0),
        lifecycle_discount_comparison,
        "renewal avg observed discount <= net_new avg observed discount",
        "With renewal win rates this high, renewal discounting should generally stay more controlled than net new discounting.",
    )

    price_loss_share = query_scalar(
        connection,
        """
        SELECT ROUND(AVG(CASE WHEN primary_loss_reason = 'price' THEN 1.0 ELSE 0.0 END), 4)
        FROM core.win_loss_details
        WHERE outcome = 'lost'
        """
    )
    add_check(checks, "price_not_every_loss", "business_relationship_realism", "critical", 0.15 <= price_loss_share <= 0.45, price_loss_share, "between 0.15 and 0.45", "Price should matter, but it should not explain every loss.")

    completeness_comparison = query_records(
        connection,
        """
        SELECT outcome, ROUND(AVG(record_completeness_score), 4) AS avg_completeness
        FROM core.win_loss_details
        GROUP BY outcome
        ORDER BY outcome
        """,
    )
    completeness_map = {row["outcome"]: row["avg_completeness"] for row in completeness_comparison}
    add_check(checks, "won_lost_completeness_gap", "won_lost_asymmetry", "critical", completeness_map.get("won", 0.0) >= completeness_map.get("lost", 1.0) + 0.20, completeness_comparison, "won avg completeness >= lost + 0.20", "Won opportunities should be materially more complete than lost ones.")

    pricing_coverage = query_records(
        connection,
        """
        WITH latest_final AS (
            SELECT opportunity_id, MAX(CASE WHEN pricing_stage = 'final' THEN 1 ELSE 0 END) AS has_final_snapshot
            FROM core.price_snapshots
            GROUP BY opportunity_id
        )
        SELECT
            o.outcome,
            ROUND(AVG(COALESCE(lf.has_final_snapshot, 0) * 1.0), 4) AS final_snapshot_coverage
        FROM core.opportunities o
        LEFT JOIN latest_final lf ON lf.opportunity_id = o.opportunity_id
        GROUP BY o.outcome
        ORDER BY o.outcome
        """,
    )
    pricing_coverage_map = {row["outcome"]: row["final_snapshot_coverage"] for row in pricing_coverage}
    add_check(checks, "pricing_maturity_gap", "won_lost_asymmetry", "critical", pricing_coverage_map.get("won", 0.0) >= pricing_coverage_map.get("lost", 1.0) + 0.25, pricing_coverage, "won final pricing coverage >= lost + 0.25", "Lost deals should more often lack mature pricing detail.")

    lost_snapshot_gap = query_scalar(
        connection,
        """
        WITH priced AS (
            SELECT o.opportunity_id, o.outcome, COUNT(ps.price_snapshot_id) AS snapshot_count
            FROM core.opportunities o
            LEFT JOIN core.price_snapshots ps ON ps.opportunity_id = o.opportunity_id
            GROUP BY o.opportunity_id, o.outcome
        )
        SELECT ROUND(AVG(CASE WHEN snapshot_count = 0 THEN 1.0 ELSE 0.0 END), 4)
        FROM priced
        WHERE outcome = 'lost'
        """
    )
    add_check(checks, "lost_deals_without_pricing", "won_lost_asymmetry", "critical", lost_snapshot_gap >= 0.10, lost_snapshot_gap, ">= 0.10", "Some lost deals should have no pricing history because they never progressed that far.")

    ambiguous_loss_capture = query_scalar(
        connection,
        """
        SELECT ROUND(AVG(CASE WHEN primary_loss_reason IS NULL THEN 1.0 ELSE 0.0 END), 4)
        FROM core.win_loss_details
        WHERE outcome = 'lost'
        """
    )
    add_check(checks, "loss_reason_ambiguity", "won_lost_asymmetry", "noncritical", 0.08 <= ambiguous_loss_capture <= 0.35, ambiguous_loss_capture, "between 0.08 and 0.35", "Lost deals should contain some ambiguity and incomplete reason capture.")

    analytic_queries = {
        "win_rate_by_discount_band": """
            WITH final_pricing AS (
                SELECT opportunity_id, MAX(discount_pct) FILTER (WHERE pricing_stage = 'final') AS final_discount
                FROM core.price_snapshots
                GROUP BY opportunity_id
            )
            SELECT
                CASE
                    WHEN final_discount < 5 THEN '0-5'
                    WHEN final_discount < 10 THEN '5-10'
                    WHEN final_discount < 15 THEN '10-15'
                    WHEN final_discount < 20 THEN '15-20'
                    ELSE '20+'
                END AS discount_band,
                COUNT(*) AS deal_count
            FROM core.opportunities o
            JOIN final_pricing fp ON fp.opportunity_id = o.opportunity_id
            WHERE final_discount IS NOT NULL
            GROUP BY 1
            HAVING COUNT(*) > 0
        """,
        "tcv_by_region_segment": """
            SELECT sales_region, segment, COUNT(*) AS deal_count
            FROM core.opportunities
            WHERE total_quote_amount IS NOT NULL
            GROUP BY 1, 2
            HAVING COUNT(*) > 0
        """,
        "term_patterns_won": """
            SELECT contract_length_months, COUNT(*) AS won_deal_count
            FROM core.opportunities
            WHERE outcome = 'won' AND contract_length_months IS NOT NULL
            GROUP BY 1
            HAVING COUNT(*) > 0
        """,
        "competitor_pricing_influence": """
            SELECT c.competitor_name, COUNT(*) AS priced_deals
            FROM core.opportunity_competitors oc
            JOIN core.competitors c ON c.competitor_id = oc.competitor_id
            JOIN core.price_snapshots ps ON ps.opportunity_id = oc.opportunity_id
            WHERE ps.pricing_stage = 'final'
            GROUP BY 1
            HAVING COUNT(*) > 0
        """,
    }
    for query_name, sql in analytic_queries.items():
        row_count = len(query_records(connection, sql))
        add_check(checks, query_name, "analytic_usefulness", "critical", row_count > 1, row_count, "> 1 rows", "Required downstream analysis query should return meaningful, non-empty results.")

    critical_checks = [check for check in checks if check.severity == "critical"]
    noncritical_checks = [check for check in checks if check.severity == "noncritical"]
    critical_passed = all(check.passed for check in critical_checks)
    noncritical_pass_rate = round(
        sum(1 for check in noncritical_checks if check.passed) / max(len(noncritical_checks), 1),
        4,
    )
    status = "pass" if critical_passed and noncritical_pass_rate >= thresholds.min_noncritical_pass_rate else "fail"

    profiles = {
        "counts_by_segment": segment_mix,
        "counts_by_region": region_mix,
        "deal_outcomes": query_records(connection, "SELECT outcome, COUNT(*) AS opportunity_count FROM core.opportunities GROUP BY outcome ORDER BY outcome"),
        "contract_length_distribution": contract_length_distribution,
        "tcv_distribution": tcv_distribution,
        "loss_reasons": loss_reason_distribution,
        "competitor_frequency": competitor_frequency,
        "won_vs_lost_completeness": completeness_comparison,
        "pressure_effect": pressure_effect,
        "lifecycle_comparison": lifecycle_comparison,
        "lifecycle_discount_comparison": lifecycle_discount_comparison,
    }

    samples = {
        "sample_won_deals": query_records(
            connection,
            """
            SELECT
                o.opportunity_external_id,
                a.account_name,
                o.segment,
                o.sales_region,
                o.lifecycle_type,
                o.contract_length_months,
                o.total_quote_amount,
                o.support_tier_requested,
                w.primary_win_reason
            FROM core.opportunities o
            JOIN core.accounts a ON a.account_id = o.account_id
            JOIN core.win_loss_details w ON w.opportunity_id = o.opportunity_id
            WHERE o.outcome = 'won'
            ORDER BY o.total_quote_amount DESC
            LIMIT 5
            """
        ),
        "sample_lost_deals": query_records(
            connection,
            """
            SELECT
                o.opportunity_external_id,
                a.account_name,
                o.segment,
                o.sales_region,
                o.lifecycle_type,
                o.contract_length_months,
                o.total_quote_amount,
                o.competitor_pressure_score,
                w.primary_loss_reason,
                w.loss_reason_detail
            FROM core.opportunities o
            JOIN core.accounts a ON a.account_id = o.account_id
            JOIN core.win_loss_details w ON w.opportunity_id = o.opportunity_id
            WHERE o.outcome = 'lost'
            ORDER BY o.competitor_pressure_score DESC, o.opportunity_id
            LIMIT 5
            """
        ),
    }

    summary = {
        "dataset_dir": str(dataset_dir) if dataset_dir else None,
        "manifest": manifest,
        "critical_passed": critical_passed,
        "noncritical_pass_rate": noncritical_pass_rate,
        "required_noncritical_pass_rate": thresholds.min_noncritical_pass_rate,
        "account_count": account_count,
        "opportunity_count": opportunity_count,
        "won_count": won_count,
        "lost_count": lost_count,
        "win_rate": win_rate,
    }
    return EvaluationReport(status=status, summary=summary, checks=checks, profiles=profiles, samples=samples)


def write_evaluation_outputs(
    report: EvaluationReport,
    output_dir: Path,
    stem: str = "candidate_evaluation",
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{stem}.json"
    markdown_path = output_dir / f"{stem}.md"

    json_path.write_text(json.dumps(report.to_dict(), indent=2, sort_keys=True), encoding="utf-8")

    passed_checks = sum(1 for check in report.checks if check.passed)
    total_checks = len(report.checks)
    critical_failures = [check for check in report.checks if check.severity == "critical" and not check.passed]
    noncritical_failures = [check for check in report.checks if check.severity == "noncritical" and not check.passed]

    markdown = [
        "# Candidate Seed Evaluation",
        "",
        f"- Status: `{report.status}`",
        f"- Passed checks: `{passed_checks}/{total_checks}`",
        f"- Critical passed: `{report.summary['critical_passed']}`",
        f"- Non-critical pass rate: `{report.summary['noncritical_pass_rate']}`",
        f"- Win rate: `{report.summary.get('win_rate', 'n/a')}`",
        "",
        "## Failing Checks",
        "",
    ]
    if not critical_failures and not noncritical_failures:
        markdown.append("All configured checks passed.")
    else:
        for check in critical_failures + noncritical_failures:
            markdown.append(f"- `{check.check_id}` [{check.severity}]: {check.message} Observed `{check.observed}` against threshold `{check.threshold}`.")

    markdown.extend(
        [
            "",
            "## Profiling Outputs",
            "",
            "### Counts By Segment",
            "",
            format_markdown_table(report.profiles.get("counts_by_segment", [])),
            "",
            "### Counts By Region",
            "",
            format_markdown_table(report.profiles.get("counts_by_region", [])),
            "",
            "### Deal Outcomes",
            "",
            format_markdown_table(report.profiles.get("deal_outcomes", [])),
            "",
            "### Contract Length Distribution",
            "",
            format_markdown_table(report.profiles.get("contract_length_distribution", [])),
            "",
            "### Total Contract Value Distribution",
            "",
            format_markdown_table([report.profiles["tcv_distribution"]] if "tcv_distribution" in report.profiles else []),
            "",
            "### Loss Reasons",
            "",
            format_markdown_table(report.profiles.get("loss_reasons", [])),
            "",
            "### Competitor Frequency",
            "",
            format_markdown_table(report.profiles.get("competitor_frequency", [])),
            "",
            "### Won vs Lost Completeness",
            "",
            format_markdown_table(report.profiles.get("won_vs_lost_completeness", [])),
            "",
            "### Discount and Competitor Pressure Patterns",
            "",
            format_markdown_table(report.profiles.get("pressure_effect", [])),
            "",
            "### Renewal vs Net New vs Expansion",
            "",
            format_markdown_table(report.profiles.get("lifecycle_comparison", [])),
            "",
            "### Discount By Lifecycle",
            "",
            format_markdown_table(report.profiles.get("lifecycle_discount_comparison", [])),
            "",
            "## Human Sanity Check",
            "",
            "### Sample Won Deals",
            "",
            format_markdown_table(report.samples.get("sample_won_deals", [])),
            "",
            "### Sample Lost Deals",
            "",
            format_markdown_table(report.samples.get("sample_lost_deals", [])),
            "",
        ]
    )

    markdown_path.write_text("\n".join(markdown) + "\n", encoding="utf-8")
    return json_path, markdown_path
