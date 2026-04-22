from __future__ import annotations
from dataclasses import replace
from pathlib import Path

from pricing_foundation import COMMERCIAL_SCENARIOS, to_serializable
from pricing_foundation.commercial_recommendation import CommercialRecommendationService
from pricing_foundation.commercial_recommendation.contracts import EscalationGuidance
from pricing_foundation.evaluator_optimizer.config import load_llm_provider_config
from pricing_foundation.evaluator_optimizer.providers import RecommendationProviderResponseError
from pricing_foundation.evaluator_optimizer.contracts import ProviderMetadata, ProviderMode
from pricing_foundation.multi_hop_recommendation import (
    FakeMultiHopSynthesisProvider,
    MultiHopEligibilityDecision,
    MultiHopOutcome,
    MultiHopRecommendationRequest,
    MultiHopRecommendationService,
    MultiHopStreamEventType,
    RecommendationMode,
    StubMultiHopSynthesisProvider,
)
from pricing_foundation.multi_hop_recommendation.contracts import MultiHopSynthesisOutput, MultiHopSynthesizedCandidate
from pricing_foundation.pricing_engine.contracts import PricePoint, ReliabilityAssessment, ReliabilityTier


class StubCommercialService:
    def __init__(self, baseline_package):
        self.baseline_package = baseline_package

    def generate_decision_ready_recommendation(self, _request):
        return self.baseline_package


def build_package(name: str):
    return CommercialRecommendationService().generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS[name])


def with_reliability(package, tier: ReliabilityTier, score: float):
    return replace(
        package,
        reliability=ReliabilityAssessment(
            tier=tier,
            score=score,
            factor_scores=package.reliability.factor_scores,
            rationale=package.reliability.rationale,
        ),
    )


def make_candidate_callback(strength: str = "cautious", soften_escalation: bool = False):
    def _callback(synthesis_input):
        baseline = synthesis_input.baseline_recommendation
        path_ids = [path.path_id for path in synthesis_input.connected_evidence_paths[:2]]
        return MultiHopSynthesisOutput(
            summary="Structured multi-hop candidate built from bounded evidence paths.",
            candidate=MultiHopSynthesizedCandidate(
                recommended_price=baseline.recommendation_choice.recommended_price,
                recommendation_strength=strength,
                term_package=baseline.term_recommendation,
                negotiation_levers=baseline.negotiation_levers,
                rationale=list(baseline.rationale) + ["Connected evidence paths widened the pricing explanation set."],
                caveats=list(baseline.caveats),
                escalation_required=False if soften_escalation else baseline.escalation_guidance.escalation_required,
                approval_recommended=False if soften_escalation else baseline.escalation_guidance.approval_recommended,
                escalation_reasons=[] if soften_escalation else baseline.escalation_guidance.reasons,
                suggested_actions=[] if soften_escalation else baseline.escalation_guidance.suggested_actions,
                evidence_path_ids=path_ids,
                recommendation_mode=RecommendationMode.MULTI_HOP_INFERRED,
                uncertainty_summary="Connected evidence helps, but the recommendation still carries bounded uncertainty.",
            ),
            provider_metadata=ProviderMetadata(provider_name="test_stub", provider_mode=ProviderMode.STUB),
        )

    return _callback


class StreamingStubProvider(StubMultiHopSynthesisProvider):
    def stream_synthesize(self, synthesis_input):
        yield {"type": "progress", "message": "OPENROUTER PROCESSING"}
        yield {"type": "reasoning", "text": "Comparing connected evidence paths"}
        yield {
            "type": "final",
            "output": make_candidate_callback()(synthesis_input),
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }


class FailingStreamingStubProvider(StubMultiHopSynthesisProvider):
    def stream_synthesize(self, synthesis_input):
        yield {"type": "progress", "message": "OPENROUTER PROCESSING"}
        raise RecommendationProviderResponseError("Streaming provider timed out while waiting for the next chunk.")


def test_low_reliability_auto_triggers_multi_hop():
    baseline = with_reliability(build_package("smb_balanced"), ReliabilityTier.LOW, 57.4)
    baseline = replace(
        baseline,
        escalation_guidance=EscalationGuidance(
            escalation_required=True,
            approval_recommended=True,
            reasons=["Reliability is below direct-use threshold."],
            suggested_actions=["Escalate for human review."],
        ),
    )
    service = MultiHopRecommendationService(
        commercial_service=StubCommercialService(baseline),
        synthesis_provider=FakeMultiHopSynthesisProvider(),
        execution_mode="offline_fake",
    )

    result = service.generate_multi_hop_decision_ready_recommendation(MultiHopRecommendationRequest(commercial_request=COMMERCIAL_SCENARIOS["smb_balanced"]))

    assert result.eligibility_assessment.decision == MultiHopEligibilityDecision.AUTO_TRIGGER
    assert result.evidence_gap_findings
    assert result.outcome == MultiHopOutcome.SYNTHESIZED_ACCEPTED
    assert result.final_recommendation_mode == RecommendationMode.MULTI_HOP_INFERRED


def test_moderate_reliability_only_suggests_multi_hop():
    baseline = with_reliability(build_package("mid_market_balanced"), ReliabilityTier.MEDIUM, 72.0)
    service = MultiHopRecommendationService(
        commercial_service=StubCommercialService(baseline),
        synthesis_provider=FakeMultiHopSynthesisProvider(),
        execution_mode="offline_fake",
    )

    result = service.generate_multi_hop_decision_ready_recommendation(MultiHopRecommendationRequest(commercial_request=COMMERCIAL_SCENARIOS["mid_market_balanced"]))

    assert result.eligibility_assessment.decision == MultiHopEligibilityDecision.SUGGEST_ONLY
    assert result.evidence_gap_findings
    assert result.outcome == MultiHopOutcome.SUGGESTED_NOT_RUN
    assert result.final_recommendation_mode == RecommendationMode.DIRECT_ANALOG


def test_high_reliability_stays_inactive():
    service = MultiHopRecommendationService(synthesis_provider=FakeMultiHopSynthesisProvider(), execution_mode="offline_fake")

    result = service.generate_multi_hop_decision_ready_recommendation(MultiHopRecommendationRequest(commercial_request=COMMERCIAL_SCENARIOS["enterprise_value_max"]))

    assert result.eligibility_assessment.decision == MultiHopEligibilityDecision.INACTIVE
    assert result.outcome == MultiHopOutcome.INACTIVE_BASELINE_KEPT
    assert result.final_recommendation_mode == RecommendationMode.DIRECT_ANALOG


def test_explicit_creative_request_runs_even_without_auto_trigger():
    provider = StubMultiHopSynthesisProvider(make_candidate_callback())
    service = MultiHopRecommendationService(synthesis_provider=provider, execution_mode="offline_stub")

    result = service.generate_multi_hop_decision_ready_recommendation(
        MultiHopRecommendationRequest(
            commercial_request=COMMERCIAL_SCENARIOS["smb_balanced"],
            creative_pricing_requested=True,
            exploration_notes="Explore creative but bounded pricing logic.",
        )
    )

    assert result.eligibility_assessment.decision == MultiHopEligibilityDecision.EXPLICIT_RUN
    assert result.outcome == MultiHopOutcome.SYNTHESIZED_ACCEPTED
    assert result.final_recommendation_mode == RecommendationMode.MULTI_HOP_INFERRED


def test_bounded_evidence_path_construction_filters_to_supported_paths():
    service = MultiHopRecommendationService(synthesis_provider=FakeMultiHopSynthesisProvider(), execution_mode="offline_fake")
    component_benchmarks = service.construct_component_benchmarks(MultiHopRecommendationRequest(commercial_request=COMMERCIAL_SCENARIOS["smb_balanced"]))
    paths = service.build_connected_evidence_paths(component_benchmarks)

    assert paths
    assert len(paths) <= 3
    assert all(path.composite_score >= 45 for path in paths)
    assert paths == sorted(paths, key=lambda item: (-item.composite_score, -item.support_strength_score, item.path_id))


def test_invalid_synthesized_output_is_rejected_with_clean_fallback():
    baseline = with_reliability(build_package("smb_balanced"), ReliabilityTier.LOW, 57.4)

    def invalid_callback(synthesis_input):
        baseline_pkg = synthesis_input.baseline_recommendation
        ceiling = baseline_pkg.recommendation_choice.benchmark_ceiling_price
        return MultiHopSynthesisOutput(
            summary="Invalid candidate.",
            candidate=MultiHopSynthesizedCandidate(
                recommended_price=PricePoint(
                    annualized_value=ceiling.annualized_value * 1.2,
                    implementation_fee=ceiling.implementation_fee,
                    total_contract_value=ceiling.total_contract_value * 1.2,
                ),
                recommendation_strength="firm",
                term_package=baseline_pkg.term_recommendation,
                negotiation_levers=baseline_pkg.negotiation_levers,
                rationale=baseline_pkg.rationale,
                caveats=baseline_pkg.caveats,
                escalation_required=baseline_pkg.escalation_guidance.escalation_required,
                approval_recommended=baseline_pkg.escalation_guidance.approval_recommended,
                escalation_reasons=baseline_pkg.escalation_guidance.reasons,
                suggested_actions=baseline_pkg.escalation_guidance.suggested_actions,
                evidence_path_ids=[path.path_id for path in synthesis_input.connected_evidence_paths[:1]],
                recommendation_mode=RecommendationMode.MULTI_HOP_INFERRED,
                uncertainty_summary="This proposal stretches beyond the supported evidence envelope.",
            ),
            provider_metadata=ProviderMetadata(provider_name="test_stub", provider_mode=ProviderMode.STUB),
        )

    service = MultiHopRecommendationService(
        commercial_service=StubCommercialService(baseline),
        synthesis_provider=StubMultiHopSynthesisProvider(invalid_callback),
        execution_mode="offline_stub",
    )

    result = service.generate_multi_hop_decision_ready_recommendation(MultiHopRecommendationRequest(commercial_request=COMMERCIAL_SCENARIOS["smb_balanced"]))

    assert result.outcome == MultiHopOutcome.SYNTHESIZED_REJECTED_BASELINE_KEPT
    assert result.final_recommendation == result.baseline_recommendation
    assert any(issue.code == "outside_benchmark_bounds" for issue in result.validation_result.issues)
    assert result.final_recommendation_mode == RecommendationMode.HYBRID_COMPONENT


def test_mode_labeling_and_escalation_preservation_hold():
    baseline = with_reliability(build_package("smb_balanced"), ReliabilityTier.LOW, 57.4)
    baseline = replace(
        baseline,
        escalation_guidance=EscalationGuidance(
            escalation_required=True,
            approval_recommended=True,
            reasons=["Escalation required because reliability is below policy."],
            suggested_actions=["Review before external use."],
        ),
    )
    service = MultiHopRecommendationService(
        commercial_service=StubCommercialService(baseline),
        synthesis_provider=StubMultiHopSynthesisProvider(make_candidate_callback(soften_escalation=True)),
        execution_mode="offline_stub",
    )

    result = service.generate_multi_hop_decision_ready_recommendation(MultiHopRecommendationRequest(commercial_request=COMMERCIAL_SCENARIOS["smb_balanced"]))

    assert result.outcome == MultiHopOutcome.SYNTHESIZED_REJECTED_BASELINE_KEPT
    assert result.final_recommendation_mode == RecommendationMode.HYBRID_COMPONENT
    assert any(issue.code == "escalation_softened" for issue in result.validation_result.issues)
    assert any(issue.code == "approval_softened" for issue in result.validation_result.issues)


def test_multi_hop_result_is_serializable_and_deterministic():
    baseline = with_reliability(build_package("smb_balanced"), ReliabilityTier.LOW, 57.4)
    service = MultiHopRecommendationService(
        commercial_service=StubCommercialService(baseline),
        synthesis_provider=StubMultiHopSynthesisProvider(make_candidate_callback()),
        execution_mode="offline_stub",
    )
    request = MultiHopRecommendationRequest(commercial_request=COMMERCIAL_SCENARIOS["smb_balanced"])

    result_one = service.generate_multi_hop_decision_ready_recommendation(request)
    result_two = service.generate_multi_hop_decision_ready_recommendation(request)
    payload = to_serializable(result_one)

    assert result_one.eligibility_assessment == result_two.eligibility_assessment
    assert result_one.outcome == result_two.outcome
    assert payload["final_recommendation_mode"] in {
        RecommendationMode.DIRECT_ANALOG.value,
        RecommendationMode.HYBRID_COMPONENT.value,
        RecommendationMode.MULTI_HOP_INFERRED.value,
    }
    assert "baseline_recommendation" in payload
    assert "component_benchmarks" in payload
    assert "connected_evidence_paths" in payload


def test_streaming_config_defaults_disable_overall_timeout_for_live_streams():
    env_path = Path(".tmp") / "streaming_test.env"
    env_path.parent.mkdir(parents=True, exist_ok=True)
    if env_path.exists():
        env_path.unlink()
    config = load_llm_provider_config(env_path=env_path)

    assert config.llm_streaming_enabled is True
    assert config.llm_stream_timeout_seconds is None
    assert config.llm_stream_reasoning_debug_enabled is False


def test_multi_hop_stream_emits_progress_then_final_result_with_stub_provider():
    baseline = with_reliability(build_package("smb_balanced"), ReliabilityTier.LOW, 57.4)
    service = MultiHopRecommendationService(
        commercial_service=StubCommercialService(baseline),
        synthesis_provider=StreamingStubProvider(make_candidate_callback()),
        execution_mode="live_openrouter",
    )

    events = list(
        service.stream_multi_hop_decision_ready_recommendation(
            MultiHopRecommendationRequest(
                commercial_request=COMMERCIAL_SCENARIOS["smb_balanced"],
                creative_pricing_requested=True,
            )
        )
    )

    event_types = [event.event_type for event in events]
    assert event_types[0] == MultiHopStreamEventType.WORKFLOW_STARTED
    assert MultiHopStreamEventType.LIVE_CALL_STARTED in event_types
    assert MultiHopStreamEventType.PROVIDER_PROGRESS in event_types
    assert MultiHopStreamEventType.VALIDATION_STARTED in event_types
    assert event_types[-1] == MultiHopStreamEventType.FINAL_RESULT
    final_payload = events[-1].payload["multi_hop_result"]
    assert final_payload.outcome == MultiHopOutcome.SYNTHESIZED_ACCEPTED


def test_multi_hop_stream_midflight_provider_failure_falls_back_cleanly():
    baseline = with_reliability(build_package("smb_balanced"), ReliabilityTier.LOW, 57.4)
    service = MultiHopRecommendationService(
        commercial_service=StubCommercialService(baseline),
        synthesis_provider=FailingStreamingStubProvider(make_candidate_callback()),
        execution_mode="live_openrouter",
    )

    events = list(
        service.stream_multi_hop_decision_ready_recommendation(
            MultiHopRecommendationRequest(
                commercial_request=COMMERCIAL_SCENARIOS["smb_balanced"],
                creative_pricing_requested=True,
            )
        )
    )

    event_types = [event.event_type for event in events]
    assert MultiHopStreamEventType.PROVIDER_PROGRESS in event_types
    assert MultiHopStreamEventType.FALLBACK_TRIGGERED in event_types
    assert event_types[-1] == MultiHopStreamEventType.FINAL_RESULT
    final_payload = events[-1].payload["multi_hop_result"]
    assert final_payload.outcome == MultiHopOutcome.PROVIDER_FAILURE_BASELINE_KEPT
    assert "timed out" in final_payload.acceptance_reason
