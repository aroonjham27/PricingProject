from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from pricing_foundation import to_serializable
from pricing_foundation.commercial_recommendation import (
    COMMERCIAL_SCENARIOS,
    CommercialRecommendationRequest,
    CommercialRecommendationService,
    CommercialScenarioVariant,
    PricingPosture,
    RecommendationConstraints,
)
from pricing_foundation.pricing_engine import (
    HybridEmbeddingComparableRetriever,
    LocalHashEmbeddingProvider,
    PricingRecommendationService,
    SCENARIO_FIXTURES,
)
from pricing_foundation.pricing_engine.contracts import RecommendationStatus, ReliabilityAssessment, ReliabilityTier


SNAPSHOT_DIR = Path(__file__).with_name("snapshots")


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


def serialize_package(package) -> dict:
    return to_serializable(package)


def guardrail_codes(result) -> set[str]:
    return {finding.code for finding in result.guardrail_findings}


def test_posture_monotonicity_for_same_deal_input_stays_within_bounds():
    # Posture should move deterministically from more win-oriented to more assertive without leaving benchmark bounds.
    _, service = build_services()
    deal_request = SCENARIO_FIXTURES["smb_net_new_low_complexity"]

    conservative = service.generate_decision_ready_recommendation(
        CommercialRecommendationRequest(
            deal_request=deal_request,
            pricing_posture=PricingPosture.CONSERVATIVE_WIN_ORIENTED,
        )
    )
    balanced = service.generate_decision_ready_recommendation(
        CommercialRecommendationRequest(
            deal_request=deal_request,
            pricing_posture=PricingPosture.BALANCED,
        )
    )
    value = service.generate_decision_ready_recommendation(
        CommercialRecommendationRequest(
            deal_request=deal_request,
            pricing_posture=PricingPosture.VALUE_MAXIMIZING,
        )
    )

    conservative_tcv = conservative.recommendation_choice.recommended_price.total_contract_value
    balanced_tcv = balanced.recommendation_choice.recommended_price.total_contract_value
    value_tcv = value.recommendation_choice.recommended_price.total_contract_value
    floor_tcv = balanced.recommendation_choice.benchmark_floor_price.total_contract_value
    target_tcv = balanced.recommendation_choice.benchmark_target_price.total_contract_value
    ceiling_tcv = balanced.recommendation_choice.benchmark_ceiling_price.total_contract_value

    assert conservative_tcv <= balanced_tcv
    assert balanced_tcv <= value_tcv
    assert floor_tcv <= conservative_tcv <= ceiling_tcv
    assert floor_tcv <= balanced_tcv <= ceiling_tcv
    assert floor_tcv <= value_tcv <= ceiling_tcv
    assert conservative_tcv <= target_tcv
    assert value_tcv >= target_tcv


def test_module6_reuses_module4_bands_and_only_moves_price_via_posture_or_guardrails():
    # Baseline benchmark facts should match Module 4 exactly, and final recommendation deltas should be attributable.
    benchmark_service, service = build_services()
    deal_request = SCENARIO_FIXTURES["smb_net_new_low_complexity"]

    module4_result = benchmark_service.generate_pricing_recommendation(deal_request)
    balanced_result = service.generate_decision_ready_recommendation(
        CommercialRecommendationRequest(deal_request=deal_request)
    )

    assert balanced_result.benchmark_facts.price_bands_result.floor == module4_result.price_bands_result.floor
    assert balanced_result.benchmark_facts.price_bands_result.target == module4_result.price_bands_result.target
    assert balanced_result.benchmark_facts.price_bands_result.ceiling == module4_result.price_bands_result.ceiling
    assert balanced_result.recommendation_choice.recommended_price == balanced_result.applied_posture.reliability_adjusted_price
    assert not guardrail_codes(balanced_result).intersection({"clamped_to_floor", "clamped_to_ceiling", "capped_by_user_constraint"})

    constrained_result = service.generate_decision_ready_recommendation(
        CommercialRecommendationRequest(
            deal_request=deal_request,
            pricing_posture=PricingPosture.VALUE_MAXIMIZING,
            constraints=RecommendationConstraints(max_total_contract_value=39_000.0),
        )
    )

    assert constrained_result.benchmark_facts.price_bands_result.floor == module4_result.price_bands_result.floor
    assert constrained_result.benchmark_facts.price_bands_result.target == module4_result.price_bands_result.target
    assert constrained_result.benchmark_facts.price_bands_result.ceiling == module4_result.price_bands_result.ceiling
    assert constrained_result.recommendation_choice.recommended_price != constrained_result.applied_posture.reliability_adjusted_price
    assert "capped_by_user_constraint" in guardrail_codes(constrained_result)


def test_constraints_prevent_forbidden_term_recommendations_and_levers():
    # Fixed commercial constraints should be respected both in the term package and in lever suggestions.
    _, service = build_services()
    request = CommercialRecommendationRequest(
        deal_request=SCENARIO_FIXTURES["mid_market_net_new_competitor"],
        constraints=RecommendationConstraints(
            fixed_term_months=12,
            fixed_support_tier=SCENARIO_FIXTURES["mid_market_net_new_competitor"].support_tier,
            implementation_scope_fixed=True,
            must_keep_bundle_shape=True,
        ),
    )

    result = service.generate_decision_ready_recommendation(request)
    lever_index = {lever.lever_name: lever for lever in result.negotiation_levers}

    assert result.term_recommendation.recommended_contract_length_months == 12
    assert result.term_recommendation.recommended_support_tier == SCENARIO_FIXTURES["mid_market_net_new_competitor"].support_tier.value
    assert "contract_length_months" in result.term_recommendation.constrained_fields
    assert "support_tier" in result.term_recommendation.constrained_fields
    assert "implementation_scope" in result.term_recommendation.constrained_fields
    assert "longer_term_commitment" not in lever_index
    assert "support_tier_adjustment" not in lever_index
    assert "bundle_expansion" not in lever_index
    assert lever_index["implementation_scope_adjustment"].blocked_by_constraint is True


def test_reliability_threshold_boundaries_are_stable_around_score_and_tier_cutoffs():
    # Threshold edges should flip behavior predictably instead of creating unstable escalation behavior.
    benchmark_service = PricingRecommendationService(
        comparable_retriever=HybridEmbeddingComparableRetriever(LocalHashEmbeddingProvider())
    )
    base = benchmark_service.generate_pricing_recommendation(SCENARIO_FIXTURES["mid_market_net_new_competitor"])

    at_threshold = replace(
        base,
        reliability=ReliabilityAssessment(
            tier=ReliabilityTier.MEDIUM,
            score=60.0,
            factor_scores=base.reliability.factor_scores,
            rationale=base.reliability.rationale,
        ),
    )
    below_score = replace(
        base,
        reliability=ReliabilityAssessment(
            tier=ReliabilityTier.MEDIUM,
            score=59.9,
            factor_scores=base.reliability.factor_scores,
            rationale=base.reliability.rationale,
        ),
    )
    below_tier = replace(
        base,
        reliability=ReliabilityAssessment(
            tier=ReliabilityTier.LOW,
            score=60.0,
            factor_scores=base.reliability.factor_scores,
            rationale=base.reliability.rationale,
        ),
    )

    threshold_result = CommercialRecommendationService(benchmark_service=StubBenchmarkService(at_threshold)).generate_decision_ready_recommendation(
        CommercialRecommendationRequest(deal_request=SCENARIO_FIXTURES["mid_market_net_new_competitor"])
    )
    below_score_result = CommercialRecommendationService(benchmark_service=StubBenchmarkService(below_score)).generate_decision_ready_recommendation(
        CommercialRecommendationRequest(deal_request=SCENARIO_FIXTURES["mid_market_net_new_competitor"])
    )
    below_tier_result = CommercialRecommendationService(benchmark_service=StubBenchmarkService(below_tier)).generate_decision_ready_recommendation(
        CommercialRecommendationRequest(deal_request=SCENARIO_FIXTURES["mid_market_net_new_competitor"])
    )

    assert "low_reliability_score" not in guardrail_codes(threshold_result)
    assert "Reliability score is below the configured threshold for direct use." not in threshold_result.escalation_guidance.reasons
    assert "low_reliability_score" in guardrail_codes(below_score_result)
    assert below_score_result.escalation_guidance.escalation_required is True
    assert "low_reliability_tier" in guardrail_codes(below_tier_result)
    assert below_tier_result.escalation_guidance.escalation_required is True


def test_weak_evidence_case_is_not_more_assertive_than_strong_evidence_case():
    # Weaker benchmark evidence should never produce a more aggressive recommendation for the same deal.
    benchmark_service = PricingRecommendationService(
        comparable_retriever=HybridEmbeddingComparableRetriever(LocalHashEmbeddingProvider())
    )
    base = benchmark_service.generate_pricing_recommendation(SCENARIO_FIXTURES["enterprise_renewal_multi_year"])
    strong = replace(
        base,
        reliability=ReliabilityAssessment(
            tier=ReliabilityTier.HIGH,
            score=90.0,
            factor_scores=base.reliability.factor_scores,
            rationale=base.reliability.rationale,
        ),
    )
    weak = replace(
        base,
        reliability=ReliabilityAssessment(
            tier=ReliabilityTier.LOW,
            score=35.0,
            factor_scores=base.reliability.factor_scores,
            rationale=["Thin and weak evidence."],
        ),
    )

    strong_result = CommercialRecommendationService(benchmark_service=StubBenchmarkService(strong)).generate_decision_ready_recommendation(
        CommercialRecommendationRequest(
            deal_request=SCENARIO_FIXTURES["enterprise_renewal_multi_year"],
            pricing_posture=PricingPosture.VALUE_MAXIMIZING,
        )
    )
    weak_result = CommercialRecommendationService(benchmark_service=StubBenchmarkService(weak)).generate_decision_ready_recommendation(
        CommercialRecommendationRequest(
            deal_request=SCENARIO_FIXTURES["enterprise_renewal_multi_year"],
            pricing_posture=PricingPosture.VALUE_MAXIMIZING,
        )
    )

    assert weak_result.recommendation_choice.recommended_price.total_contract_value <= strong_result.recommendation_choice.recommended_price.total_contract_value
    assert weak_result.recommendation_choice.recommendation_strength in {"cautious", "insufficient"}
    assert strong_result.recommendation_choice.recommendation_strength == "firm"
    assert weak_result.escalation_guidance.escalation_required is True


def test_scenario_comparison_matches_standalone_outputs_and_is_order_independent():
    # Scenario comparison should preserve the baseline package, reflect standalone variant outputs, and ignore variant order.
    _, service = build_services()
    baseline_request = COMMERCIAL_SCENARIOS["smb_balanced"]
    variant_a = CommercialScenarioVariant(
        label="36_month_term",
        deal_request=replace(baseline_request.deal_request, contract_length_months=36),
    )
    variant_b = CommercialScenarioVariant(
        label="premium_support",
        deal_request=replace(baseline_request.deal_request, support_tier=SCENARIO_FIXTURES["mid_market_net_new_competitor"].support_tier),
    )

    package_ab = service.generate_decision_ready_recommendation(
        replace(baseline_request, scenario_variants=[variant_a, variant_b])
    )
    package_ba = service.generate_decision_ready_recommendation(
        replace(baseline_request, scenario_variants=[variant_b, variant_a])
    )
    standalone_baseline = service.generate_decision_ready_recommendation(replace(baseline_request, scenario_variants=[]))
    standalone_a = service.generate_decision_ready_recommendation(
        CommercialRecommendationRequest(deal_request=variant_a.deal_request)
    )
    standalone_b = service.generate_decision_ready_recommendation(
        CommercialRecommendationRequest(deal_request=variant_b.deal_request)
    )

    assert serialize_package(package_ab.recommendation_choice) == serialize_package(standalone_baseline.recommendation_choice)
    assert serialize_package(package_ab.term_recommendation) == serialize_package(standalone_baseline.term_recommendation)

    comparisons_ab = {item.label: item for item in package_ab.scenario_comparisons}
    comparisons_ba = {item.label: item for item in package_ba.scenario_comparisons}

    assert serialize_package(comparisons_ab["36_month_term"]) == serialize_package(comparisons_ba["36_month_term"])
    assert serialize_package(comparisons_ab["premium_support"]) == serialize_package(comparisons_ba["premium_support"])

    assert comparisons_ab["36_month_term"].recommended_total_contract_value == standalone_a.recommendation_choice.recommended_price.total_contract_value
    assert comparisons_ab["36_month_term"].reliability_score == standalone_a.reliability.score
    assert comparisons_ab["36_month_term"].recommended_contract_length_months == standalone_a.term_recommendation.recommended_contract_length_months
    assert comparisons_ab["premium_support"].recommended_total_contract_value == standalone_b.recommendation_choice.recommended_price.total_contract_value
    assert comparisons_ab["premium_support"].recommended_support_tier == standalone_b.term_recommendation.recommended_support_tier


def test_golden_response_snapshot_smb_balanced():
    # Snapshot protects the external recommendation contract from accidental drift.
    _, service = build_services()
    result = serialize_package(service.generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS["smb_balanced"]))
    snapshot = json.loads((SNAPSHOT_DIR / "commercial_smb_balanced.json").read_text(encoding="utf-8"))

    assert result == snapshot


def test_golden_response_snapshot_enterprise_value_max():
    # A second snapshot covers a materially different posture and enterprise multi-year shape.
    _, service = build_services()
    result = serialize_package(service.generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS["enterprise_value_max"]))
    snapshot = json.loads((SNAPSHOT_DIR / "commercial_enterprise_value_max.json").read_text(encoding="utf-8"))

    assert result == snapshot
