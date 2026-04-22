from __future__ import annotations

from dataclasses import replace

from pricing_foundation.commercial_recommendation import CommercialRecommendationRequest, CommercialRecommendationService
from pricing_foundation.commercial_recommendation.contracts import EscalationGuidance
from pricing_foundation.evaluator_optimizer import RecommendationEvaluatorOptimizerService, StubRecommendationLLMProvider
from pricing_foundation.evaluator_optimizer.contracts import (
    EvaluationFinding,
    EvaluatorDisposition,
    EvaluatorOutput,
    OptimizedRecommendationCandidate,
    OptimizerOutput,
    ProviderMetadata,
    ProviderMode,
)
from pricing_foundation.multi_hop_recommendation import MultiHopRecommendationService, StubMultiHopSynthesisProvider
from pricing_foundation.multi_hop_recommendation.contracts import MultiHopSynthesisOutput, MultiHopSynthesizedCandidate, RecommendationMode
from pricing_foundation.pricing_agent import PricingAgentFinalMode, PricingAgentRoutingDecision, PricingAgentService, summarize_pricing_agent_result
from pricing_foundation.pricing_engine import PricingRecommendationRequest, to_serializable
from pricing_foundation.pricing_engine.contracts import ReliabilityAssessment, ReliabilityTier


def _base_request() -> PricingRecommendationRequest:
    return PricingRecommendationRequest.from_dict(
        {
            "customer_segment": "smb",
            "region": "NA",
            "lifecycle_type": "net_new",
            "annual_transactions": 180000,
            "user_count": 85,
            "contract_length_months": 12,
            "product_bundle": "single_product",
            "support_tier": "standard",
            "implementation_complexity": "low",
            "competitor_present": False,
            "competitor_name": None,
            "product_family": "visibility",
        }
    )


def _build_package_with_reliability(score: float) -> object:
    service = CommercialRecommendationService()
    package = service.generate_decision_ready_recommendation(CommercialRecommendationRequest(deal_request=_base_request()))
    if score >= 80:
        tier = ReliabilityTier.HIGH
    elif score >= 60:
        tier = ReliabilityTier.MEDIUM
    elif score >= 40:
        tier = ReliabilityTier.LOW
    else:
        tier = ReliabilityTier.INSUFFICIENT
    escalation_required = score < 60
    approval_recommended = score < 60
    return replace(
        package,
        reliability=ReliabilityAssessment(
            tier=tier,
            score=score,
            factor_scores=dict(package.reliability.factor_scores),
            rationale=list(package.reliability.rationale),
        ),
        escalation_guidance=EscalationGuidance(
            escalation_required=escalation_required,
            approval_recommended=approval_recommended,
            reasons=["Low reliability requires human review."] if escalation_required else list(package.escalation_guidance.reasons),
            suggested_actions=["Escalate before external use."] if escalation_required else list(package.escalation_guidance.suggested_actions),
        ),
    )


class StaticCommercialRecommendationService(CommercialRecommendationService):
    def __init__(self, package) -> None:
        super().__init__()
        self.package = package

    def generate_decision_ready_recommendation(self, commercial_request: CommercialRecommendationRequest):
        return self.package


def _optimizer_provider() -> StubRecommendationLLMProvider:
    evaluator = EvaluatorOutput(
        disposition=EvaluatorDisposition.OPTIMIZE,
        should_optimize=True,
        overall_summary="Baseline could be refined without changing benchmark facts.",
        findings=[
            EvaluationFinding(
                category="explanation_quality",
                score=72.0,
                assessment="mixed",
                summary="Baseline rationale is sound but can be tightened.",
            )
        ],
        strengths=["Benchmark facts are anchored."],
        weaknesses=["Recommendation framing is slightly loose."],
        suggested_improvements=["Tighten the recommendation rationale."],
        provider_metadata=ProviderMetadata(
            provider_name="stub_optimizer",
            provider_mode=ProviderMode.STUB,
        ),
    )
    candidate = OptimizedRecommendationCandidate(
        recommended_price=None,
        recommendation_strength="moderate",
        term_package=None,
        negotiation_levers=None,
        rationale=["Optimizer preserved benchmark facts while tightening the recommendation framing."],
        caveats=["Validation preserved the baseline bounds and escalation signals."],
        escalation_required=False,
        approval_recommended=False,
        escalation_reasons=[],
        suggested_actions=[],
    )
    optimizer = OptimizerOutput(
        summary="Generated a safe refinement candidate.",
        candidate=candidate,
        provider_metadata=ProviderMetadata(
            provider_name="stub_optimizer",
            provider_mode=ProviderMode.STUB,
        ),
    )
    return StubRecommendationLLMProvider(evaluate_response=evaluator, optimize_response=optimizer)


def _multi_hop_provider() -> StubMultiHopSynthesisProvider:
    def _response(synthesis_input):
        baseline = synthesis_input.baseline_recommendation
        candidate = MultiHopSynthesizedCandidate(
            recommended_price=baseline.recommendation_choice.recommended_price,
            recommendation_strength="conditional",
            term_package=baseline.term_recommendation,
            negotiation_levers=baseline.negotiation_levers,
            rationale=list(baseline.rationale) + ["Multi-hop reasoning widened the evidence explanation."],
            caveats=list(baseline.caveats),
            escalation_required=baseline.escalation_guidance.escalation_required,
            approval_recommended=baseline.escalation_guidance.approval_recommended,
            escalation_reasons=list(baseline.escalation_guidance.reasons),
            suggested_actions=list(baseline.escalation_guidance.suggested_actions),
            evidence_path_ids=[path.path_id for path in synthesis_input.connected_evidence_paths[:2]],
            recommendation_mode=RecommendationMode.MULTI_HOP_INFERRED,
            uncertainty_summary="Connected evidence widens the explanation, but the direct analog base is still limited.",
        )
        return MultiHopSynthesisOutput(
            summary="Stub multi-hop synthesis accepted the bounded evidence set.",
            candidate=candidate,
            provider_metadata=ProviderMetadata(
                provider_name="stub_multi_hop",
                provider_mode=ProviderMode.STUB,
            ),
        )

    return StubMultiHopSynthesisProvider(response=_response)


def test_structured_direct_recommendation_routes_cleanly() -> None:
    service = PricingAgentService()

    result = service.run_structured_pricing_agent(_base_request())

    assert result.routing_decision.decision == PricingAgentRoutingDecision.DIRECT_RECOMMENDATION
    assert result.final_recommendation is not None
    assert result.final_recommendation_mode == PricingAgentFinalMode.DIRECT_ANALOG
    assert result.multi_hop_suggestion is None


def test_natural_language_normalization_is_conservative_about_missing_fields() -> None:
    service = PricingAgentService()
    text = "Need pricing for an SMB net new NA visibility deal with a 12-month term and standard support."

    result = service.run_nl_pricing_agent(text)

    assert result.normalized_request.parsed_fields["customer_segment"] == "smb"
    assert result.normalized_request.parsed_fields["region"] == "NA"
    assert "scale_driver" in result.normalized_request.missing_required_fields
    assert "product_bundle" in result.normalized_request.missing_required_fields
    assert "implementation_complexity" in result.normalized_request.missing_required_fields
    assert result.routing_decision.decision == PricingAgentRoutingDecision.INSUFFICIENT_INPUT


def test_live_optimized_path_uses_existing_evaluator_optimizer_workflow() -> None:
    commercial_service = CommercialRecommendationService()
    optimizer_service = RecommendationEvaluatorOptimizerService(
        commercial_service=commercial_service,
        provider=_optimizer_provider(),
        execution_mode="offline_stub",
    )
    service = PricingAgentService(
        commercial_service=commercial_service,
        evaluator_optimizer_service=optimizer_service,
        multi_hop_service=MultiHopRecommendationService(commercial_service=commercial_service),
    )

    result = service.run_structured_pricing_agent(
        {
            **to_serializable(_base_request()),
            "live_optimization_requested": True,
        }
    )

    assert result.routing_decision.decision == PricingAgentRoutingDecision.LIVE_OPTIMIZED_RECOMMENDATION
    assert result.evaluator_optimizer_result is not None
    assert result.final_recommendation is not None
    assert result.final_recommendation_mode in {PricingAgentFinalMode.DIRECT_ANALOG, PricingAgentFinalMode.OPTIMIZED_DIRECT}


def test_multi_hop_auto_trigger_runs_for_low_reliability_case() -> None:
    low_package = _build_package_with_reliability(57.4)
    commercial_service = StaticCommercialRecommendationService(low_package)
    service = PricingAgentService(
        commercial_service=commercial_service,
        multi_hop_service=MultiHopRecommendationService(
            commercial_service=commercial_service,
            synthesis_provider=_multi_hop_provider(),
            execution_mode="offline_stub",
        ),
    )

    result = service.run_structured_pricing_agent(_base_request())

    assert result.routing_decision.decision == PricingAgentRoutingDecision.MULTI_HOP_RECOMMENDATION
    assert result.multi_hop_result is not None
    assert result.final_recommendation_mode == PricingAgentFinalMode.MULTI_HOP_INFERRED
    assert result.escalation_required is True


def test_multi_hop_suggest_only_returns_metadata_without_auto_running() -> None:
    medium_package = _build_package_with_reliability(72.0)
    commercial_service = StaticCommercialRecommendationService(medium_package)
    service = PricingAgentService(commercial_service=commercial_service)

    result = service.run_structured_pricing_agent(_base_request())

    assert result.routing_decision.decision == PricingAgentRoutingDecision.DIRECT_RECOMMENDATION
    assert result.multi_hop_suggestion is not None
    assert result.multi_hop_suggestion.suggested is True
    assert result.multi_hop_result is None


def test_explicit_creative_override_routes_to_multi_hop_even_when_reliability_is_high() -> None:
    high_package = _build_package_with_reliability(88.0)
    commercial_service = StaticCommercialRecommendationService(high_package)
    service = PricingAgentService(
        commercial_service=commercial_service,
        multi_hop_service=MultiHopRecommendationService(
            commercial_service=commercial_service,
            synthesis_provider=_multi_hop_provider(),
            execution_mode="offline_stub",
        ),
    )

    result = service.run_nl_pricing_agent(
        "Need creative pricing for an SMB net new NA visibility deal with 180k annual transactions, 85 users, a 12-month single-product contract, standard support, and low implementation complexity."
    )

    assert result.routing_decision.decision == PricingAgentRoutingDecision.MULTI_HOP_RECOMMENDATION
    assert result.routing_decision.exploratory is True
    assert result.multi_hop_result is not None
    assert result.escalation_required is False


def test_insufficient_input_returns_guidance_instead_of_bluffing() -> None:
    service = PricingAgentService()

    result = service.run_nl_pricing_agent("Need pricing for an enterprise renewal in EMEA.")

    assert result.routing_decision.decision == PricingAgentRoutingDecision.INSUFFICIENT_INPUT
    assert result.missing_information is not None
    assert "scale_driver" in result.missing_information.missing_required_fields
    assert result.final_recommendation is None


def test_routing_is_deterministic_for_the_same_request() -> None:
    service = PricingAgentService()
    payload = {
        **to_serializable(_base_request()),
        "live_optimization_requested": True,
    }

    first = service.run_structured_pricing_agent(payload)
    second = service.run_structured_pricing_agent(payload)

    assert first.routing_decision == second.routing_decision


def test_agent_result_is_serializable_and_summary_renders() -> None:
    service = PricingAgentService()

    result = service.run_structured_pricing_agent(_base_request())
    payload = to_serializable(result)
    summary = summarize_pricing_agent_result(result)

    assert payload["routing_decision"]["decision"] == PricingAgentRoutingDecision.DIRECT_RECOMMENDATION.value
    assert "baseline_recommendation" in payload
    assert "final_recommendation" in payload
    assert "Pricing Agent Result" in summary
