from __future__ import annotations

from dataclasses import replace

from pricing_foundation import to_serializable
from pricing_foundation.commercial_recommendation import (
    COMMERCIAL_SCENARIOS,
    CommercialPolicyConfig,
    CommercialRecommendationRequest,
    CommercialRecommendationService,
    PricingPosture,
)
from pricing_foundation.pricing_engine import (
    HybridEmbeddingComparableRetriever,
    LocalHashEmbeddingProvider,
    PricingRecommendationService,
    SCENARIO_FIXTURES,
)
from pricing_foundation.pricing_engine.contracts import PricePoint, RecommendationStatus, ReliabilityAssessment, ReliabilityTier


class StubBenchmarkService:
    def __init__(self, benchmark_result):
        self.benchmark_result = benchmark_result

    def generate_pricing_recommendation(self, _request):
        return self.benchmark_result


def build_services():
    benchmark_service = PricingRecommendationService(
        comparable_retriever=HybridEmbeddingComparableRetriever(LocalHashEmbeddingProvider())
    )
    commercial_service = CommercialRecommendationService(benchmark_service=benchmark_service)
    return benchmark_service, commercial_service


def test_commercial_recommendation_is_deterministic():
    _, service = build_services()
    request = COMMERCIAL_SCENARIOS["smb_balanced"]

    first = to_serializable(service.generate_decision_ready_recommendation(request))
    second = to_serializable(service.generate_decision_ready_recommendation(request))

    assert first == second


def test_module6_reuses_module4_benchmark_output():
    benchmark_service, service = build_services()
    request = COMMERCIAL_SCENARIOS["smb_balanced"]

    module4_result = benchmark_service.generate_pricing_recommendation(request.deal_request)
    module6_result = service.generate_decision_ready_recommendation(request)

    assert to_serializable(module6_result.benchmark_facts) == to_serializable(module4_result)


def test_pricing_posture_shifts_are_ordered_and_bounded():
    _, service = build_services()
    conservative = service.generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS["smb_win_oriented"])
    balanced = service.generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS["smb_balanced"])
    value = service.generate_decision_ready_recommendation(
        CommercialRecommendationRequest(
            deal_request=SCENARIO_FIXTURES["smb_net_new_low_complexity"],
            pricing_posture=PricingPosture.VALUE_MAXIMIZING,
        )
    )

    assert conservative.recommendation_choice.recommended_price.total_contract_value <= balanced.recommendation_choice.recommended_price.total_contract_value
    assert balanced.recommendation_choice.recommended_price.total_contract_value <= value.recommendation_choice.recommended_price.total_contract_value
    assert balanced.recommendation_choice.benchmark_floor_price.total_contract_value <= balanced.recommendation_choice.recommended_price.total_contract_value <= balanced.recommendation_choice.benchmark_ceiling_price.total_contract_value
    assert value.recommendation_choice.benchmark_target_price.total_contract_value <= value.recommendation_choice.recommended_price.total_contract_value <= value.recommendation_choice.benchmark_ceiling_price.total_contract_value


def test_low_reliability_case_triggers_caution_and_reduces_assertiveness():
    benchmark_service = PricingRecommendationService(
        comparable_retriever=HybridEmbeddingComparableRetriever(LocalHashEmbeddingProvider())
    )
    base = benchmark_service.generate_pricing_recommendation(SCENARIO_FIXTURES["mid_market_net_new_competitor"])
    weakened = replace(
        base,
        reliability=ReliabilityAssessment(
            tier=ReliabilityTier.LOW,
            score=35.0,
            factor_scores={"comparable_count": 8.0, "match_strength": 10.0},
            rationale=["Weak benchmark support."],
        ),
    )
    service = CommercialRecommendationService(benchmark_service=StubBenchmarkService(weakened))
    request = CommercialRecommendationRequest(
        deal_request=SCENARIO_FIXTURES["mid_market_net_new_competitor"],
        pricing_posture=PricingPosture.VALUE_MAXIMIZING,
    )

    result = service.generate_decision_ready_recommendation(request)

    assert result.escalation_guidance.escalation_required
    assert result.recommendation_choice.recommended_price.total_contract_value <= result.recommendation_choice.benchmark_target_price.total_contract_value
    assert any(finding.severity in {"caution", "review"} for finding in result.guardrail_findings)


def test_constrained_term_package_respects_fixed_fields():
    _, service = build_services()
    result = service.generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS["constrained_fixed_term_and_support"])

    assert result.term_recommendation.recommended_contract_length_months == 12
    assert result.term_recommendation.recommended_support_tier == SCENARIO_FIXTURES["mid_market_net_new_competitor"].support_tier.value
    assert "contract_length_months" in result.term_recommendation.constrained_fields
    assert "support_tier" in result.term_recommendation.constrained_fields


def test_negotiation_levers_are_structured_and_non_redundant():
    _, service = build_services()
    result = service.generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS["smb_balanced"])

    lever_names = [lever.lever_name for lever in result.negotiation_levers]
    assert len(lever_names) == len(set(lever_names))
    assert len(lever_names) >= 4
    assert all(lever.rationale for lever in result.negotiation_levers)
    assert all(lever.benchmark_basis for lever in result.negotiation_levers)


def test_scenario_comparison_makes_tradeoffs_explicit():
    _, service = build_services()
    result = service.generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS["term_comparison_12_vs_36"])

    assert len(result.scenario_comparisons) == 1
    comparison = result.scenario_comparisons[0]
    assert comparison.label == "36_month_term"
    assert comparison.price_delta_vs_baseline is not None
    assert len(comparison.notable_tradeoffs) > 0


def test_outputs_are_tool_ready_and_serializable():
    _, service = build_services()
    result = service.generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS["expansion_bundle_increase"])
    payload = to_serializable(result)

    assert payload["status"] in {
        RecommendationStatus.OK.value,
        RecommendationStatus.INSUFFICIENT_BENCHMARKS.value,
    }
    assert "benchmark_facts" in payload
    assert "recommendation_choice" in payload
    assert "applied_posture" in payload
    assert "term_recommendation" in payload
    assert "negotiation_levers" in payload
    assert "guardrail_findings" in payload
    assert "scenario_comparisons" in payload
    assert "escalation_guidance" in payload


def test_guardrails_flag_extreme_band_spread_and_threshold_review():
    benchmark_service = PricingRecommendationService(
        comparable_retriever=HybridEmbeddingComparableRetriever(LocalHashEmbeddingProvider())
    )
    base = benchmark_service.generate_pricing_recommendation(SCENARIO_FIXTURES["smb_net_new_low_complexity"])
    widened_price_bands = replace(
        base.price_bands_result,
        floor=PricePoint(annualized_value=20_000.0, implementation_fee=5_000.0, total_contract_value=25_000.0),
        target=PricePoint(annualized_value=40_000.0, implementation_fee=6_000.0, total_contract_value=46_000.0),
        ceiling=PricePoint(annualized_value=100_000.0, implementation_fee=25_000.0, total_contract_value=125_000.0),
    )
    strong_reliability = replace(
        base.reliability,
        tier=ReliabilityTier.HIGH,
        score=88.0,
    )
    modified = replace(base, price_bands_result=widened_price_bands, reliability=strong_reliability)
    service = CommercialRecommendationService(benchmark_service=StubBenchmarkService(modified))
    request = CommercialRecommendationRequest(
        deal_request=SCENARIO_FIXTURES["smb_net_new_low_complexity"],
        pricing_posture=PricingPosture.VALUE_MAXIMIZING,
        policy_config=CommercialPolicyConfig(approval_threshold_total_contract_value=60_000.0),
    )

    result = service.generate_decision_ready_recommendation(request)

    finding_codes = {finding.code for finding in result.guardrail_findings}
    assert "wide_benchmark_band" in finding_codes
    assert result.escalation_guidance.approval_recommended
