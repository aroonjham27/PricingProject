from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass

from .contracts import (
    BenchmarkSignal,
    ComparableDeal,
    ComparableDealsResult,
    ContractTermBenchmarksResult,
    DistributionItem,
    PriceBandsResult,
    PricePoint,
    PricingRecommendationRequest,
    RecommendationStatus,
    ReliabilityAssessment,
    ReliabilityTier,
    ValidationIssue,
    WinRateAssociationPoint,
    WinRateImpactResult,
)
from .repository import ContractTermRecord, PricingInputRecord

MIN_PRICE_COMPARABLES = 8
MIN_SENSITIVITY_COMPARABLES = 12
MIN_TERM_COMPARABLES = 5


@dataclass(frozen=True)
class ScoredComparable:
    record: PricingInputRecord
    score: float
    matched_on: list[str]
    exact_lifecycle: bool
    exact_bundle: bool


def validate_request(request: PricingRecommendationRequest) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if request.contract_length_months < 6 or request.contract_length_months > 120:
        issues.append(
            ValidationIssue(
                field_name="contract_length_months",
                code="invalid_range",
                message="Contract length must be between 6 and 120 months.",
            )
        )
    if request.annual_transactions is None and request.user_count is None:
        issues.append(
            ValidationIssue(
                field_name="annual_transactions,user_count",
                code="missing_scale_driver",
                message="At least one scale driver is required: annual_transactions or user_count.",
            )
        )
    if request.annual_transactions is not None and request.annual_transactions <= 0:
        issues.append(
            ValidationIssue(
                field_name="annual_transactions",
                code="invalid_value",
                message="Annual transactions must be greater than zero when supplied.",
            )
        )
    if request.user_count is not None and request.user_count <= 0:
        issues.append(
            ValidationIssue(
                field_name="user_count",
                code="invalid_value",
                message="User count must be greater than zero when supplied.",
            )
        )
    if request.requested_comparable_count < 3 or request.requested_comparable_count > 25:
        issues.append(
            ValidationIssue(
                field_name="requested_comparable_count",
                code="invalid_range",
                message="Requested comparable count must be between 3 and 25.",
            )
        )
    if request.competitor_name and request.competitor_present is False:
        issues.append(
            ValidationIssue(
                field_name="competitor_name",
                code="conflict",
                message="competitor_name cannot be supplied when competitor_present is false.",
            )
        )
    return issues


def log_scale_closeness(request_value: int | None, candidate_value: int | None) -> float | None:
    if request_value is None or candidate_value is None or request_value <= 0 or candidate_value <= 0:
        return None
    distance = abs(math.log(request_value) - math.log(candidate_value))
    return max(0.0, 1.0 - (distance / math.log(4.0)))


def term_closeness(request_term: int, candidate_term: int | None) -> float | None:
    if candidate_term is None:
        return None
    return max(0.0, 1.0 - (abs(request_term - candidate_term) / 24.0))


def weighted_quantile(values: list[float], weights: list[float], quantile: float) -> float:
    ordered = sorted(zip(values, weights, strict=False), key=lambda item: item[0])
    total_weight = sum(weights)
    threshold = total_weight * quantile
    running_weight = 0.0
    for value, weight in ordered:
        running_weight += weight
        if running_weight >= threshold:
            return value
    return ordered[-1][0]


def weighted_average(values: list[float], weights: list[float]) -> float:
    total_weight = sum(weights)
    if total_weight <= 0:
        raise ValueError("Weights must sum to a positive number.")
    return sum(value * weight for value, weight in zip(values, weights, strict=False)) / total_weight


def top_distribution(values: list[str | None], top_n: int = 3) -> list[DistributionItem]:
    filtered = [value for value in values if value]
    if not filtered:
        return []
    counter = Counter(filtered)
    total = sum(counter.values())
    return [
        DistributionItem(value=value, count=count, share=round(count / total, 4))
        for value, count in counter.most_common(top_n)
    ]


def normalized_text(value: str | None) -> str | None:
    return value.strip().lower() if value is not None else None


def score_candidate(request: PricingRecommendationRequest, record: PricingInputRecord) -> ScoredComparable:
    contributions: list[tuple[str, float, float]] = []

    def add_score(name: str, weight: float, score: float | None) -> None:
        if score is not None:
            contributions.append((name, weight, max(0.0, min(score, 1.0))))

    add_score("lifecycle", 24.0, 1.0 if record.customer_lifecycle_type == request.lifecycle_type.value else 0.0)
    add_score("segment", 18.0, 1.0 if record.segment == request.customer_segment.value else 0.0)
    add_score("region", 10.0, 1.0 if normalized_text(record.sales_region) == request.region.value.lower() else 0.0)
    add_score("bundle", 10.0, 1.0 if record.bundle_flag == request.bundle_flag else 0.0)
    add_score("support_tier", 8.0, 1.0 if record.support_tier_requested == request.support_tier.value else 0.0)
    add_score(
        "implementation_complexity",
        8.0,
        1.0 if record.implementation_complexity == request.implementation_complexity.value else 0.0,
    )
    add_score("term_length", 8.0, term_closeness(request.contract_length_months, record.term_months))
    add_score("user_count", 12.0, log_scale_closeness(request.user_count, record.estimated_users))
    add_score("annual_transactions", 12.0, log_scale_closeness(request.annual_transactions, record.annual_transaction_estimate))
    if request.product_family:
        add_score("product_family", 5.0, 1.0 if normalized_text(record.primary_product_family) == normalized_text(request.product_family) else 0.0)
    if request.competitor_present is not None:
        add_score("competitor_present", 4.0, 1.0 if record.competitor_present_flag == request.competitor_present else 0.0)
    if request.competitor_name:
        add_score("competitor_name", 3.0, 1.0 if normalized_text(record.primary_competitor_name) == normalized_text(request.competitor_name) else 0.0)

    max_weight = sum(weight for _, weight, _ in contributions)
    weighted_score = sum(weight * score for _, weight, score in contributions)
    normalized_score = 100.0 * (weighted_score / max_weight) if max_weight > 0 else 0.0
    matched_on = [name for name, _, score in contributions if score >= 0.999]
    matched_on.extend(name for name, _, score in contributions if 0.5 <= score < 0.999)

    return ScoredComparable(
        record=record,
        score=round(normalized_score, 4),
        matched_on=matched_on[:8],
        exact_lifecycle=record.customer_lifecycle_type == request.lifecycle_type.value,
        exact_bundle=record.bundle_flag == request.bundle_flag,
    )


def select_scored_comparables(
    request: PricingRecommendationRequest,
    records: list[PricingInputRecord],
    require_benchmark_ready: bool,
) -> tuple[list[ScoredComparable], int, int, list[str]]:
    if require_benchmark_ready:
        pool = [
            record
            for record in records
            if record.pricing_benchmark_ready_flag
            and record.outcome == "won"
            and record.total_contract_value is not None
            and record.annualized_contract_value is not None
        ]
    else:
        pool = [
            record
            for record in records
            if record.mature_pricing_flag
            and record.total_contract_value is not None
            and record.annualized_contract_value is not None
        ]

    exact_lifecycle_pool = [record for record in pool if record.customer_lifecycle_type == request.lifecycle_type.value]
    applied_filters = ["semantic.vw_pricing_inputs", "non-null total_contract_value", "non-null annualized_contract_value"]
    applied_filters.append("won benchmark-ready deals" if require_benchmark_ready else "mature-pricing deals across wins and losses")

    base_pool = exact_lifecycle_pool if len(exact_lifecycle_pool) >= MIN_PRICE_COMPARABLES else pool
    if base_pool is exact_lifecycle_pool:
        applied_filters.append("exact lifecycle cohort retained")
    else:
        applied_filters.append("lifecycle cohort broadened due to thin exact-match pool")

    scored = [score_candidate(request, record) for record in base_pool]
    scored.sort(
        key=lambda item: (
            -item.score,
            0 if item.exact_lifecycle else 1,
            0 if item.exact_bundle else 1,
            abs((item.record.term_months or request.contract_length_months) - request.contract_length_months),
            item.record.opportunity_id,
        )
    )

    threshold = 45.0
    filtered = [item for item in scored if item.score >= threshold]
    if len(filtered) < MIN_PRICE_COMPARABLES:
        threshold = 35.0
        filtered = [item for item in scored if item.score >= threshold]
        applied_filters.append("score threshold relaxed to 35 due to thin comparable set")
    else:
        applied_filters.append("score threshold 45")
    return filtered, len(exact_lifecycle_pool), len(pool), applied_filters


def build_comparable_result(
    request: PricingRecommendationRequest,
    scored_comparables: list[ScoredComparable],
    exact_lifecycle_pool_size: int,
    benchmark_pool_size: int,
    applied_filters: list[str],
    insufficiency_reasons: list[str] | None = None,
) -> ComparableDealsResult:
    status = RecommendationStatus.OK if not insufficiency_reasons else RecommendationStatus.INSUFFICIENT_BENCHMARKS
    comparable_deals = [
        ComparableDeal(
            opportunity_id=item.record.opportunity_id,
            opportunity_external_id=item.record.opportunity_external_id,
            account_name=item.record.account_name,
            segment=item.record.segment,
            sales_region=item.record.sales_region,
            lifecycle_type=item.record.customer_lifecycle_type,
            outcome=item.record.outcome,
            match_score=item.score,
            matched_on=item.matched_on,
            term_months=item.record.term_months,
            user_count=item.record.estimated_users,
            annual_transactions=item.record.annual_transaction_estimate,
            primary_product_family=item.record.primary_product_family,
            bundle_flag=item.record.bundle_flag,
            support_tier=item.record.support_tier_requested,
            implementation_complexity=item.record.implementation_complexity,
            competitor_present=item.record.competitor_present_flag,
            primary_competitor_name=item.record.primary_competitor_name,
            total_contract_value=item.record.total_contract_value,
            annualized_contract_value=item.record.annualized_contract_value,
            implementation_fee=item.record.implementation_fee,
            effective_discount_pct=item.record.effective_discount_pct,
            price_per_user=item.record.price_per_user,
            price_per_1000_transactions=item.record.price_per_1000_transactions,
            pricing_benchmark_ready_flag=item.record.pricing_benchmark_ready_flag,
            mature_pricing_flag=item.record.mature_pricing_flag,
            pricing_detail_completeness_pct=item.record.pricing_detail_completeness_pct,
            term_detail_completeness_pct=item.record.term_detail_completeness_pct,
            data_reliability_tier=item.record.data_reliability_tier,
        )
        for item in scored_comparables[: request.requested_comparable_count]
    ]
    return ComparableDealsResult(
        status=status,
        request=request,
        comparable_deals=comparable_deals,
        exact_lifecycle_pool_size=exact_lifecycle_pool_size,
        benchmark_pool_size=benchmark_pool_size,
        applied_filters=applied_filters,
        insufficiency_reasons=insufficiency_reasons or [],
    )


def _build_signal_from_metric(
    scored_comparables: list[ScoredComparable],
    metric_name: str,
    transform,
    weight: float,
    notes: str,
) -> BenchmarkSignal | None:
    values: list[float] = []
    weights: list[float] = []
    for item in scored_comparables:
        transformed = transform(item.record)
        if transformed is None or transformed <= 0:
            continue
        values.append(float(transformed))
        weights.append(max(0.1, item.score / 100.0) ** 2)
    if len(values) < MIN_PRICE_COMPARABLES:
        return None
    return BenchmarkSignal(
        signal_name=metric_name,
        metric_name=metric_name,
        coverage_count=len(values),
        floor_value=round(weighted_quantile(values, weights, 0.25), 2),
        target_value=round(weighted_quantile(values, weights, 0.55), 2),
        ceiling_value=round(weighted_quantile(values, weights, 0.75), 2),
        weight=weight,
        notes=notes,
    )


def compute_price_bands(request: PricingRecommendationRequest, scored_comparables: list[ScoredComparable]) -> PriceBandsResult:
    insufficiency_reasons: list[str] = []
    if len(scored_comparables) < MIN_PRICE_COMPARABLES:
        insufficiency_reasons.append("Too few benchmark-ready comparable deals for credible price guidance.")
        return PriceBandsResult(
            status=RecommendationStatus.INSUFFICIENT_BENCHMARKS,
            request=request,
            comparable_count=len(scored_comparables),
            floor=None,
            target=None,
            ceiling=None,
            benchmark_signals=[],
            insufficiency_reasons=insufficiency_reasons,
        )

    acv_signal = _build_signal_from_metric(
        scored_comparables,
        "annualized_contract_value",
        lambda record: record.annualized_contract_value,
        0.5,
        "Direct annualized comparable value from governed benchmark-ready analogs.",
    )
    user_signal = _build_signal_from_metric(
        scored_comparables,
        "price_per_user",
        lambda record: record.price_per_user * request.user_count if record.price_per_user and request.user_count else None,
        0.25,
        "Scaled from comparable price-per-user benchmarks when user count is supplied.",
    )
    transaction_signal = _build_signal_from_metric(
        scored_comparables,
        "price_per_1000_transactions",
        lambda record: (
            record.price_per_1000_transactions * (request.annual_transactions / 1000.0)
            if record.price_per_1000_transactions and request.annual_transactions
            else None
        ),
        0.25,
        "Scaled from comparable price-per-1000-transactions benchmarks when transaction volume is supplied.",
    )
    implementation_signal = _build_signal_from_metric(
        scored_comparables,
        "implementation_fee",
        lambda record: record.implementation_fee,
        1.0,
        "Comparable implementation fee benchmark, added separately from recurring annualized value.",
    )

    signals = [signal for signal in (acv_signal, user_signal, transaction_signal) if signal]
    if not signals:
        insufficiency_reasons.append("Comparable deals lack enough recurring-value coverage for deterministic price bands.")
        return PriceBandsResult(
            status=RecommendationStatus.INSUFFICIENT_BENCHMARKS,
            request=request,
            comparable_count=len(scored_comparables),
            floor=None,
            target=None,
            ceiling=None,
            benchmark_signals=[signal for signal in (implementation_signal,) if signal],
            insufficiency_reasons=insufficiency_reasons,
        )

    normalized_weights = [signal.weight for signal in signals]
    floor_acv = weighted_average([signal.floor_value for signal in signals], normalized_weights)
    target_acv = weighted_average([signal.target_value for signal in signals], normalized_weights)
    ceiling_acv = weighted_average([signal.ceiling_value for signal in signals], normalized_weights)
    ceiling_acv = max(target_acv, ceiling_acv)

    implementation_floor = implementation_signal.floor_value if implementation_signal else 0.0
    implementation_target = implementation_signal.target_value if implementation_signal else implementation_floor
    implementation_ceiling = implementation_signal.ceiling_value if implementation_signal else implementation_target

    term_years = request.contract_length_months / 12.0
    floor_point = PricePoint(
        annualized_value=round(min(floor_acv, target_acv), 2),
        implementation_fee=round(min(implementation_floor, implementation_target), 2),
        total_contract_value=round((min(floor_acv, target_acv) * term_years) + min(implementation_floor, implementation_target), 2),
    )
    target_point = PricePoint(
        annualized_value=round(target_acv, 2),
        implementation_fee=round(implementation_target, 2),
        total_contract_value=round((target_acv * term_years) + implementation_target, 2),
    )
    ceiling_point = PricePoint(
        annualized_value=round(ceiling_acv, 2),
        implementation_fee=round(max(implementation_target, implementation_ceiling), 2),
        total_contract_value=round((ceiling_acv * term_years) + max(implementation_target, implementation_ceiling), 2),
    )

    benchmark_signals = signals + ([implementation_signal] if implementation_signal else [])
    return PriceBandsResult(
        status=RecommendationStatus.OK,
        request=request,
        comparable_count=len(scored_comparables),
        floor=floor_point,
        target=target_point,
        ceiling=ceiling_point,
        benchmark_signals=benchmark_signals,
        insufficiency_reasons=[],
    )


def estimate_win_rate_impact(
    request: PricingRecommendationRequest,
    scored_sensitivity_comparables: list[ScoredComparable],
    price_bands_result: PriceBandsResult,
) -> WinRateImpactResult:
    if price_bands_result.status != RecommendationStatus.OK:
        return WinRateImpactResult(
            status=RecommendationStatus.INSUFFICIENT_BENCHMARKS,
            request=request,
            baseline_win_rate=None,
            cohort_sample_size=len(scored_sensitivity_comparables),
            position_points=[],
            insufficiency_reasons=["Cannot estimate win-rate sensitivity without price bands."],
        )

    if len(scored_sensitivity_comparables) < MIN_SENSITIVITY_COMPARABLES:
        return WinRateImpactResult(
            status=RecommendationStatus.INSUFFICIENT_BENCHMARKS,
            request=request,
            baseline_win_rate=None,
            cohort_sample_size=len(scored_sensitivity_comparables),
            position_points=[],
            insufficiency_reasons=["Too few mature-pricing comparable deals for historical win-rate association."],
        )

    exact_lifecycle = [item for item in scored_sensitivity_comparables if item.record.customer_lifecycle_type == request.lifecycle_type.value]
    baseline_pool = exact_lifecycle if len(exact_lifecycle) >= MIN_SENSITIVITY_COMPARABLES else scored_sensitivity_comparables
    baseline_win_rate = round(sum(1.0 for item in baseline_pool if item.record.win_flag) / len(baseline_pool), 4)

    points: list[WinRateAssociationPoint] = []
    for label, annualized_value, total_value in (
        ("floor", price_bands_result.floor.annualized_value, price_bands_result.floor.total_contract_value),
        ("target", price_bands_result.target.annualized_value, price_bands_result.target.total_contract_value),
        ("ceiling", price_bands_result.ceiling.annualized_value, price_bands_result.ceiling.total_contract_value),
    ):
        band_multiplier = 0.10
        matching = [
            item
            for item in baseline_pool
            if item.record.annualized_contract_value is not None
            and abs(item.record.annualized_contract_value - annualized_value) / annualized_value <= band_multiplier
        ]
        if len(matching) < MIN_SENSITIVITY_COMPARABLES:
            band_multiplier = 0.18
            matching = [
                item
                for item in baseline_pool
                if item.record.annualized_contract_value is not None
                and abs(item.record.annualized_contract_value - annualized_value) / annualized_value <= band_multiplier
            ]
        sample_size = len(matching)
        associated_win_rate = round(sum(1.0 for item in matching if item.record.win_flag) / sample_size, 4) if sample_size else None
        discounts = [item.record.effective_discount_pct for item in matching if item.record.effective_discount_pct is not None]
        avg_discount = round(sum(discounts) / len(discounts), 2) if discounts else None
        notes = (
            "Historical association from mature-pricing analogs within +/-10% of this annualized price position."
            if band_multiplier == 0.10
            else "Historical association from mature-pricing analogs within +/-18% because the tighter band was thin."
        )
        points.append(
            WinRateAssociationPoint(
                price_position=label,
                annualized_value=round(annualized_value, 2),
                total_contract_value=round(total_value, 2),
                sample_size=sample_size,
                associated_win_rate=associated_win_rate,
                avg_discount_pct=avg_discount,
                notes=notes,
            )
        )

    return WinRateImpactResult(
        status=RecommendationStatus.OK,
        request=request,
        baseline_win_rate=baseline_win_rate,
        cohort_sample_size=len(baseline_pool),
        position_points=points,
        insufficiency_reasons=[],
    )


def summarize_common_contract_terms(
    request: PricingRecommendationRequest,
    scored_comparables: list[ScoredComparable],
    contract_terms: list[ContractTermRecord],
) -> ContractTermBenchmarksResult:
    comparable_ids = {item.record.opportunity_id for item in scored_comparables}
    relevant_contracts = [record for record in contract_terms if record.opportunity_id in comparable_ids]
    if len(relevant_contracts) < MIN_TERM_COMPARABLES:
        return ContractTermBenchmarksResult(
            status=RecommendationStatus.INSUFFICIENT_BENCHMARKS,
            request=request,
            comparable_contract_count=len(relevant_contracts),
            common_contract_lengths=[],
            common_support_tiers=[],
            common_overage_policies=[],
            common_volume_commitments=[],
            custom_terms_share=None,
            median_payment_terms_days=None,
            avg_renewal_uplift_pct=None,
            avg_price_hold_months=None,
            implementation_fee_floor=None,
            implementation_fee_target=None,
            implementation_fee_ceiling=None,
            notes=[],
            insufficiency_reasons=["Comparable contract set is too thin for strong term guidance."],
        )

    implementation_fees = sorted(record.total_implementation_fee for record in relevant_contracts if record.total_implementation_fee is not None)
    payment_terms = sorted(record.first_term_payment_terms_days for record in relevant_contracts if record.first_term_payment_terms_days is not None)
    renewal_uplifts = [record.avg_renewal_uplift_pct for record in relevant_contracts if record.avg_renewal_uplift_pct is not None]
    price_hold_months = [record.max_price_hold_months for record in relevant_contracts if record.max_price_hold_months is not None]
    custom_term_values = [1.0 if record.custom_terms_flag else 0.0 for record in relevant_contracts if record.custom_terms_flag is not None]

    def percentile(values: list[float], fraction: float) -> float | None:
        if not values:
            return None
        index = min(len(values) - 1, max(0, math.floor((len(values) - 1) * fraction)))
        return float(values[index])

    notes: list[str] = []
    if len(relevant_contracts) < 10:
        notes.append("Term guidance is based on a limited contract subset and should be treated as directional.")

    return ContractTermBenchmarksResult(
        status=RecommendationStatus.OK,
        request=request,
        comparable_contract_count=len(relevant_contracts),
        common_contract_lengths=top_distribution([str(record.contract_duration_months) for record in relevant_contracts if record.contract_duration_months is not None]),
        common_support_tiers=top_distribution([record.first_term_support_tier for record in relevant_contracts]),
        common_overage_policies=top_distribution([record.first_term_overage_policy_type for record in relevant_contracts]),
        common_volume_commitments=top_distribution([record.first_term_volume_commitment_type for record in relevant_contracts]),
        custom_terms_share=round(sum(custom_term_values) / len(custom_term_values), 4) if custom_term_values else None,
        median_payment_terms_days=float(payment_terms[len(payment_terms) // 2]) if payment_terms else None,
        avg_renewal_uplift_pct=round(sum(renewal_uplifts) / len(renewal_uplifts), 2) if renewal_uplifts else None,
        avg_price_hold_months=round(sum(price_hold_months) / len(price_hold_months), 2) if price_hold_months else None,
        implementation_fee_floor=round(percentile(implementation_fees, 0.25), 2) if percentile(implementation_fees, 0.25) is not None else None,
        implementation_fee_target=round(percentile(implementation_fees, 0.50), 2) if percentile(implementation_fees, 0.50) is not None else None,
        implementation_fee_ceiling=round(percentile(implementation_fees, 0.75), 2) if percentile(implementation_fees, 0.75) is not None else None,
        notes=notes,
        insufficiency_reasons=[],
    )


def score_recommendation_reliability(
    request: PricingRecommendationRequest,
    issues: list[ValidationIssue],
    comparable_result: ComparableDealsResult,
    price_bands_result: PriceBandsResult,
    win_rate_result: WinRateImpactResult,
    term_result: ContractTermBenchmarksResult,
) -> ReliabilityAssessment:
    if issues:
        return ReliabilityAssessment(
            tier=ReliabilityTier.INSUFFICIENT,
            score=0.0,
            factor_scores={"input_validity": 0.0},
            rationale=[issue.message for issue in issues],
        )

    comparable_scores = [deal.match_score for deal in comparable_result.comparable_deals]
    exact_lifecycle_share = sum(1.0 for deal in comparable_result.comparable_deals if deal.lifecycle_type == request.lifecycle_type.value) / max(1, len(comparable_result.comparable_deals))
    exact_bundle_share = sum(1.0 for deal in comparable_result.comparable_deals if deal.bundle_flag == request.bundle_flag) / max(1, len(comparable_result.comparable_deals))
    completeness_values = [deal.pricing_detail_completeness_pct for deal in comparable_result.comparable_deals if deal.pricing_detail_completeness_pct is not None]
    avg_pricing_completeness = sum(completeness_values) / len(completeness_values) if completeness_values else 0.0
    input_completeness = 1.0
    if request.competitor_present is None:
        input_completeness -= 0.05
    if request.competitor_name is None and request.competitor_present:
        input_completeness -= 0.05
    if request.product_family is None:
        input_completeness -= 0.05

    factor_scores = {
        "comparable_count": min(30.0, (len(comparable_result.comparable_deals) / 15.0) * 30.0),
        "match_strength": (sum(comparable_scores) / max(1, len(comparable_scores))) * 0.25,
        "pricing_completeness": avg_pricing_completeness * 20.0,
        "lifecycle_match": exact_lifecycle_share * 10.0,
        "bundle_match": exact_bundle_share * 5.0,
        "input_completeness": input_completeness * 5.0,
        "term_support": min(5.0, (term_result.comparable_contract_count / 10.0) * 5.0),
    }
    score = round(sum(factor_scores.values()), 2)
    if price_bands_result.status != RecommendationStatus.OK:
        score = min(score, 35.0)
    if win_rate_result.status != RecommendationStatus.OK:
        score -= 5.0

    if score >= 80:
        tier = ReliabilityTier.HIGH
    elif score >= 60:
        tier = ReliabilityTier.MEDIUM
    elif score >= 40:
        tier = ReliabilityTier.LOW
    else:
        tier = ReliabilityTier.INSUFFICIENT

    rationale = [
        f"Comparable deal count: {len(comparable_result.comparable_deals)}",
        f"Average comparable match score: {round(sum(comparable_scores) / max(1, len(comparable_scores)), 2)}",
        f"Exact lifecycle share among top comparables: {round(exact_lifecycle_share, 2)}",
        f"Average pricing completeness: {round(avg_pricing_completeness, 2)}",
    ]
    if term_result.status != RecommendationStatus.OK:
        rationale.append("Contract-term guidance is thinner than the pricing benchmark cohort.")
    return ReliabilityAssessment(tier=tier, score=max(0.0, score), factor_scores=factor_scores, rationale=rationale)


def derive_key_influences(
    request: PricingRecommendationRequest,
    comparable_result: ComparableDealsResult,
    price_bands_result: PriceBandsResult,
    win_rate_result: WinRateImpactResult,
    term_result: ContractTermBenchmarksResult,
) -> list[str]:
    influences: list[str] = []
    if comparable_result.comparable_deals:
        top_match = comparable_result.comparable_deals[0]
        influences.append(
            f"Top analogs were driven by {', '.join(top_match.matched_on[:4])} matches, with a leading comparable score of {round(top_match.match_score, 1)}."
        )
    for signal in price_bands_result.benchmark_signals[:3]:
        influences.append(
            f"{signal.signal_name} contributed using {signal.coverage_count} governed analogs and a benchmark target of {signal.target_value:,.2f}."
        )
    if win_rate_result.status == RecommendationStatus.OK and win_rate_result.baseline_win_rate is not None:
        influences.append(
            f"The {request.lifecycle_type.value} cohort baseline win rate in the sensitivity benchmark set was {win_rate_result.baseline_win_rate:.2%}."
        )
    if term_result.status == RecommendationStatus.OK and term_result.custom_terms_share is not None:
        influences.append(
            f"Comparable contracts showed custom terms on {term_result.custom_terms_share:.1%} of signed analogs."
        )
    return influences[:5]
