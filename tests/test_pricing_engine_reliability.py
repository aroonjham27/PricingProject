from __future__ import annotations

from pricing_foundation.pricing_engine.contracts import (
    ComparableDeal,
    ComparableDealsResult,
    ContractTermBenchmarksResult,
    CustomerSegment,
    ImplementationComplexity,
    LifecycleType,
    PriceBandsResult,
    PricingRecommendationRequest,
    PricePoint,
    ProductBundle,
    RecommendationStatus,
    ReliabilityTier,
    SalesRegion,
    SupportTier,
    ValidationIssue,
    WinRateAssociationPoint,
    WinRateImpactResult,
)
from pricing_foundation.pricing_engine.logic import score_recommendation_reliability


def make_request() -> PricingRecommendationRequest:
    return PricingRecommendationRequest(
        customer_segment=CustomerSegment.MID_MARKET,
        region=SalesRegion.EMEA,
        lifecycle_type=LifecycleType.NET_NEW,
        contract_length_months=24,
        product_bundle=ProductBundle.SINGLE_PRODUCT,
        support_tier=SupportTier.PREMIUM,
        implementation_complexity=ImplementationComplexity.MEDIUM,
        annual_transactions=1_200_000,
        user_count=450,
        competitor_present=True,
        competitor_name="GlobalFlow",
        product_family="visibility",
        requested_comparable_count=15,
    )


def make_comparable_deal(
    request: PricingRecommendationRequest,
    index: int,
    *,
    match_score: float,
    pricing_completeness: float,
    exact_lifecycle: bool = True,
    exact_bundle: bool = True,
) -> ComparableDeal:
    return ComparableDeal(
        opportunity_id=1_000 + index,
        opportunity_external_id=f"OPP-{1_000 + index:05d}",
        account_name=f"Comparable {index}",
        segment=request.customer_segment.value,
        sales_region=request.region.value.lower(),
        lifecycle_type=request.lifecycle_type.value if exact_lifecycle else LifecycleType.RENEWAL.value,
        outcome="won",
        match_score=match_score,
        matched_on=["segment", "region", "lifecycle"],
        term_months=request.contract_length_months,
        user_count=request.user_count,
        annual_transactions=request.annual_transactions,
        primary_product_family=request.product_family,
        bundle_flag=request.bundle_flag if exact_bundle else (not request.bundle_flag),
        support_tier=request.support_tier.value,
        implementation_complexity=request.implementation_complexity.value,
        competitor_present=bool(request.competitor_present),
        primary_competitor_name=request.competitor_name,
        total_contract_value=200_000.0 + (index * 1_000.0),
        annualized_contract_value=90_000.0 + (index * 500.0),
        implementation_fee=25_000.0 + (index * 100.0),
        effective_discount_pct=15.0,
        price_per_user=140.0,
        price_per_1000_transactions=80.0,
        pricing_benchmark_ready_flag=True,
        mature_pricing_flag=True,
        pricing_detail_completeness_pct=pricing_completeness,
        term_detail_completeness_pct=1.0,
        data_reliability_tier="high",
    )


def make_comparable_result(
    request: PricingRecommendationRequest,
    *,
    count: int,
    match_score: float,
    pricing_completeness: float,
    exact_lifecycle_count: int | None = None,
    exact_bundle_count: int | None = None,
) -> ComparableDealsResult:
    lifecycle_count = count if exact_lifecycle_count is None else exact_lifecycle_count
    bundle_count = count if exact_bundle_count is None else exact_bundle_count
    deals = [
        make_comparable_deal(
            request,
            index=index,
            match_score=match_score,
            pricing_completeness=pricing_completeness,
            exact_lifecycle=index < lifecycle_count,
            exact_bundle=index < bundle_count,
        )
        for index in range(count)
    ]
    return ComparableDealsResult(
        status=RecommendationStatus.OK,
        request=request,
        comparable_deals=deals,
        exact_lifecycle_pool_size=max(count, lifecycle_count),
        benchmark_pool_size=max(100, count),
        applied_filters=["semantic.vw_pricing_inputs", "won benchmark-ready deals"],
        insufficiency_reasons=[],
    )


def make_price_bands_result(request: PricingRecommendationRequest, status: RecommendationStatus = RecommendationStatus.OK) -> PriceBandsResult:
    if status != RecommendationStatus.OK:
        return PriceBandsResult(
            status=status,
            request=request,
            comparable_count=0,
            floor=None,
            target=None,
            ceiling=None,
            benchmark_signals=[],
            insufficiency_reasons=["Too few benchmark-ready comparable deals for credible price guidance."],
        )
    return PriceBandsResult(
        status=RecommendationStatus.OK,
        request=request,
        comparable_count=15,
        floor=PricePoint(annualized_value=70_000.0, implementation_fee=20_000.0, total_contract_value=160_000.0),
        target=PricePoint(annualized_value=90_000.0, implementation_fee=25_000.0, total_contract_value=205_000.0),
        ceiling=PricePoint(annualized_value=120_000.0, implementation_fee=30_000.0, total_contract_value=270_000.0),
        benchmark_signals=[],
        insufficiency_reasons=[],
    )


def make_win_rate_result(request: PricingRecommendationRequest, status: RecommendationStatus = RecommendationStatus.OK) -> WinRateImpactResult:
    if status != RecommendationStatus.OK:
        return WinRateImpactResult(
            status=status,
            request=request,
            baseline_win_rate=None,
            cohort_sample_size=0,
            position_points=[],
            insufficiency_reasons=["Cannot estimate win-rate sensitivity without price bands."],
        )
    return WinRateImpactResult(
        status=RecommendationStatus.OK,
        request=request,
        baseline_win_rate=0.58,
        cohort_sample_size=130,
        position_points=[
            WinRateAssociationPoint(
                price_position="target",
                annualized_value=90_000.0,
                total_contract_value=205_000.0,
                sample_size=20,
                associated_win_rate=0.62,
                avg_discount_pct=15.0,
                notes="Historical association sample.",
            )
        ],
        insufficiency_reasons=[],
    )


def make_term_result(
    request: PricingRecommendationRequest,
    *,
    contract_count: int,
    status: RecommendationStatus = RecommendationStatus.OK,
) -> ContractTermBenchmarksResult:
    insufficiency = [] if status == RecommendationStatus.OK else ["Comparable contract set is too thin for strong term guidance."]
    return ContractTermBenchmarksResult(
        status=status,
        request=request,
        comparable_contract_count=contract_count,
        common_contract_lengths=[],
        common_support_tiers=[],
        common_overage_policies=[],
        common_volume_commitments=[],
        custom_terms_share=0.5 if status == RecommendationStatus.OK else None,
        median_payment_terms_days=30.0 if status == RecommendationStatus.OK else None,
        avg_renewal_uplift_pct=5.0 if status == RecommendationStatus.OK else None,
        avg_price_hold_months=3.0 if status == RecommendationStatus.OK else None,
        implementation_fee_floor=20_000.0 if status == RecommendationStatus.OK else None,
        implementation_fee_target=25_000.0 if status == RecommendationStatus.OK else None,
        implementation_fee_ceiling=30_000.0 if status == RecommendationStatus.OK else None,
        notes=[],
        insufficiency_reasons=insufficiency,
    )


def test_reliability_strong_evidence_case_is_high_and_structured():
    # Proves reliability represents strong benchmark evidence, not just a returned result.
    request = make_request()
    reliability = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=15, match_score=95.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )

    assert reliability.tier == ReliabilityTier.HIGH
    assert reliability.score >= 80
    assert set(reliability.factor_scores) >= {
        "comparable_count",
        "match_strength",
        "pricing_completeness",
        "lifecycle_match",
        "bundle_match",
        "input_completeness",
        "term_support",
    }
    assert len(reliability.rationale) >= 4


def test_reliability_drops_with_weak_benchmark_depth():
    # Proves thinner comparable depth meaningfully lowers reliability even if other factors stay strong.
    request = make_request()
    strong = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=15, match_score=95.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )
    weak_depth = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=4, match_score=95.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )

    assert weak_depth.score < strong.score
    assert strong.score - weak_depth.score >= 10


def test_reliability_drops_with_weaker_match_quality():
    # Proves weaker alignment on lifecycle/bundle/match score lowers reliability directionally.
    request = make_request()
    strong = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=15, match_score=95.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )
    weak_match = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(
            request,
            count=15,
            match_score=55.0,
            pricing_completeness=1.0,
            exact_lifecycle_count=5,
            exact_bundle_count=6,
        ),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )

    assert weak_match.score < strong.score
    assert weak_match.factor_scores["match_strength"] < strong.factor_scores["match_strength"]
    assert weak_match.factor_scores["lifecycle_match"] < strong.factor_scores["lifecycle_match"]


def test_reliability_drops_with_lower_pricing_completeness():
    # Proves weaker pricing-field completeness lowers benchmark trust even when matching stays strong.
    request = make_request()
    strong = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=15, match_score=95.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )
    weaker_completeness = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=15, match_score=95.0, pricing_completeness=0.45),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )

    assert weaker_completeness.score < strong.score
    assert weaker_completeness.factor_scores["pricing_completeness"] < strong.factor_scores["pricing_completeness"]


def test_reliability_reflects_thin_term_support_without_collapsing():
    # Proves thin term support weakens reliability while still allowing a pricing recommendation to remain usable.
    request = make_request()
    strong = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=15, match_score=95.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )
    thin_terms = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=15, match_score=95.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=0, status=RecommendationStatus.INSUFFICIENT_BENCHMARKS),
    )

    assert thin_terms.score < strong.score
    assert thin_terms.factor_scores["term_support"] < strong.factor_scores["term_support"]
    assert any("thinner" in line.lower() or "term" in line.lower() for line in thin_terms.rationale)


def test_reliability_is_zero_for_insufficient_input():
    # Proves missing critical inputs cannot produce misleading positive reliability.
    request = make_request()
    issues = [
        ValidationIssue(
            field_name="annual_transactions,user_count",
            code="missing_scale_driver",
            message="At least one scale driver is required: annual_transactions or user_count.",
        )
    ]
    reliability = score_recommendation_reliability(
        request=request,
        issues=issues,
        comparable_result=make_comparable_result(request, count=15, match_score=95.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )

    assert reliability.score == 0.0
    assert reliability.tier == ReliabilityTier.INSUFFICIENT
    assert reliability.factor_scores == {"input_validity": 0.0}


def test_reliability_is_capped_low_for_insufficient_benchmarks():
    # Proves valid input with weak benchmark support cannot appear strong.
    request = make_request()
    reliability = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=6, match_score=92.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request, status=RecommendationStatus.INSUFFICIENT_BENCHMARKS),
        win_rate_result=make_win_rate_result(request, status=RecommendationStatus.INSUFFICIENT_BENCHMARKS),
        term_result=make_term_result(request, contract_count=2, status=RecommendationStatus.INSUFFICIENT_BENCHMARKS),
    )

    assert reliability.score <= 35
    assert reliability.tier in {ReliabilityTier.LOW, ReliabilityTier.INSUFFICIENT}


def test_reliability_monotonic_ordering_across_evidence_strength_cases():
    # Proves reliability orders strong evidence above weaker depth, match, completeness, and term-support cases.
    request = make_request()
    strong = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=15, match_score=95.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )
    weak_depth = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=4, match_score=95.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )
    weak_match = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(
            request,
            count=15,
            match_score=55.0,
            pricing_completeness=1.0,
            exact_lifecycle_count=5,
            exact_bundle_count=6,
        ),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )
    low_completeness = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=15, match_score=95.0, pricing_completeness=0.45),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=20),
    )
    thin_terms = score_recommendation_reliability(
        request=request,
        issues=[],
        comparable_result=make_comparable_result(request, count=15, match_score=95.0, pricing_completeness=1.0),
        price_bands_result=make_price_bands_result(request),
        win_rate_result=make_win_rate_result(request),
        term_result=make_term_result(request, contract_count=0, status=RecommendationStatus.INSUFFICIENT_BENCHMARKS),
    )

    assert strong.score > weak_depth.score
    assert strong.score > weak_match.score
    assert strong.score > low_completeness.score
    assert strong.score > thin_terms.score
