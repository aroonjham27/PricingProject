from __future__ import annotations

from pricing_foundation.commercial_recommendation import CommercialRecommendationService
from pricing_foundation.evaluator_optimizer import RecommendationProviderError
from pricing_foundation.evaluator_optimizer.contracts import ProviderMode
from pricing_foundation.pricing_engine import to_serializable
from pricing_foundation.pricing_engine.repository import SemanticPricingRepository

from .contracts import (
    MultiHopStreamEvent,
    MultiHopStreamEventType,
    MultiHopEligibilityDecision,
    MultiHopOutcome,
    MultiHopRecommendationRequest,
    MultiHopRecommendationResult,
    MultiHopRunMetadata,
    MultiHopSynthesisInput,
    MultiHopSynthesisOutput,
    RecommendationMode,
)
from .logic import (
    analyze_evidence_gaps,
    assess_multi_hop_eligibility,
    build_connected_evidence_paths,
    construct_component_benchmarks,
    merge_multi_hop_candidate,
    validate_multi_hop_output,
)
from .providers import FakeMultiHopSynthesisProvider, MultiHopSynthesisProvider


class MultiHopRecommendationService:
    def __init__(
        self,
        commercial_service: CommercialRecommendationService | None = None,
        synthesis_provider: MultiHopSynthesisProvider | None = None,
        execution_mode: str = "offline_fake",
        repository: SemanticPricingRepository | None = None,
    ) -> None:
        self.commercial_service = commercial_service or CommercialRecommendationService()
        self.synthesis_provider = synthesis_provider or FakeMultiHopSynthesisProvider()
        self.execution_mode = execution_mode
        benchmark_repository = getattr(getattr(self.commercial_service, "benchmark_service", None), "repository", None)
        self.repository = repository or benchmark_repository or SemanticPricingRepository()
        self._pricing_records = self.repository.load_pricing_inputs()

    def get_baseline_recommendation(self, request: MultiHopRecommendationRequest):
        return self.commercial_service.generate_decision_ready_recommendation(request.commercial_request)

    def assess_multi_hop_eligibility(self, request: MultiHopRecommendationRequest, baseline):
        return assess_multi_hop_eligibility(request, baseline)

    def analyze_evidence_gaps(self, baseline):
        return analyze_evidence_gaps(baseline)

    def construct_component_benchmarks(self, request: MultiHopRecommendationRequest):
        return construct_component_benchmarks(request, self._pricing_records)

    def build_connected_evidence_paths(self, component_benchmarks):
        return build_connected_evidence_paths(component_benchmarks)

    def synthesize_multi_hop_recommendation(self, synthesis_input: MultiHopSynthesisInput):
        try:
            response = self.synthesis_provider.synthesize(synthesis_input)
        except RecommendationProviderError as exc:
            return None, str(exc)
        if isinstance(response, MultiHopSynthesisOutput):
            return response, None
        return None, "Multi-hop synthesis provider returned a malformed response, so the deterministic baseline was preserved."

    def _reasoning_debug_enabled(self) -> bool:
        config = getattr(self.synthesis_provider, "config", None)
        return bool(getattr(config, "llm_stream_reasoning_debug_enabled", False))

    def stream_multi_hop_decision_ready_recommendation(self, request: MultiHopRecommendationRequest):
        yield MultiHopStreamEvent(
            event_type=MultiHopStreamEventType.WORKFLOW_STARTED,
            stage="workflow",
            message="Starting multi-hop pricing workflow.",
            payload={"execution_mode": self.execution_mode},
        )
        baseline = self.get_baseline_recommendation(request)
        yield MultiHopStreamEvent(
            event_type=MultiHopStreamEventType.BASELINE_READY,
            stage="baseline",
            message="Baseline recommendation is ready.",
            payload={
                "reliability_score": baseline.reliability.score,
                "reliability_tier": baseline.reliability.tier.value,
                "recommended_total_contract_value": baseline.recommendation_choice.recommended_price.total_contract_value
                if baseline.recommendation_choice.recommended_price is not None
                else None,
            },
        )

        eligibility = self.assess_multi_hop_eligibility(request, baseline)
        yield MultiHopStreamEvent(
            event_type=MultiHopStreamEventType.ELIGIBILITY_ASSESSED,
            stage="eligibility",
            message="Multi-hop eligibility has been assessed.",
            payload=to_serializable(eligibility),
        )

        evidence_gaps = self.analyze_evidence_gaps(baseline)
        component_benchmarks = self.construct_component_benchmarks(request)
        connected_paths = self.build_connected_evidence_paths(component_benchmarks)
        yield MultiHopStreamEvent(
            event_type=MultiHopStreamEventType.EVIDENCE_CONSTRUCTED,
            stage="evidence",
            message="Bounded evidence neighborhoods and connected paths are ready.",
            payload={
                "evidence_gap_count": len(evidence_gaps),
                "component_benchmark_count": len(component_benchmarks),
                "connected_path_count": len(connected_paths),
            },
        )

        if eligibility.decision == MultiHopEligibilityDecision.INACTIVE:
            result = MultiHopRecommendationResult(
                baseline_recommendation=baseline,
                eligibility_assessment=eligibility,
                evidence_gap_findings=evidence_gaps,
                component_benchmarks=component_benchmarks,
                connected_evidence_paths=connected_paths,
                synthesis_output=None,
                validation_result=None,
                final_recommendation=baseline,
                final_recommendation_mode=RecommendationMode.DIRECT_ANALOG,
                outcome=MultiHopOutcome.INACTIVE_BASELINE_KEPT,
                acceptance_reason="Direct analog evidence is strong enough that multi-hop mode remained inactive.",
                provider_metadata=None,
                run_metadata=MultiHopRunMetadata(self.execution_mode, False, False, "inactive", False, False),
            )
            yield MultiHopStreamEvent(
                event_type=MultiHopStreamEventType.FINAL_RESULT,
                stage="final",
                message="Multi-hop remained inactive; baseline recommendation kept.",
                payload={"multi_hop_result": result},
            )
            return

        if eligibility.decision == MultiHopEligibilityDecision.SUGGEST_ONLY:
            result = MultiHopRecommendationResult(
                baseline_recommendation=baseline,
                eligibility_assessment=eligibility,
                evidence_gap_findings=evidence_gaps,
                component_benchmarks=component_benchmarks,
                connected_evidence_paths=connected_paths,
                synthesis_output=None,
                validation_result=None,
                final_recommendation=baseline,
                final_recommendation_mode=RecommendationMode.DIRECT_ANALOG,
                outcome=MultiHopOutcome.SUGGESTED_NOT_RUN,
                acceptance_reason="Multi-hop evidence was surfaced as an option but was not auto-run at this reliability level.",
                provider_metadata=None,
                run_metadata=MultiHopRunMetadata(self.execution_mode, False, False, "suggested", False, True),
            )
            yield MultiHopStreamEvent(
                event_type=MultiHopStreamEventType.FINAL_RESULT,
                stage="final",
                message="Multi-hop was suggested but not run automatically.",
                payload={"multi_hop_result": result},
            )
            return

        synthesis_input = MultiHopSynthesisInput(
            baseline_recommendation=baseline,
            eligibility_assessment=eligibility,
            evidence_gap_findings=evidence_gaps,
            component_benchmarks=component_benchmarks,
            connected_evidence_paths=connected_paths,
            execution_mode=self.execution_mode,
            exploration_notes=request.exploration_notes,
        )

        if not hasattr(self.synthesis_provider, "stream_synthesize"):
            result = self.generate_multi_hop_decision_ready_recommendation(request)
            yield MultiHopStreamEvent(
                event_type=MultiHopStreamEventType.FINAL_RESULT,
                stage="final",
                message="Streaming is unavailable for this provider; returned fallback synchronous result.",
                payload={"multi_hop_result": result},
            )
            return

        yield MultiHopStreamEvent(
            event_type=MultiHopStreamEventType.LIVE_CALL_STARTED,
            stage="provider",
            message="Calling live multi-hop synthesis provider.",
            payload={"provider": self.execution_mode},
        )
        try:
            final_output = None
            for item in self.synthesis_provider.stream_synthesize(synthesis_input):
                item_type = item.get("type")
                if item_type == "progress":
                    yield MultiHopStreamEvent(
                        event_type=MultiHopStreamEventType.PROVIDER_PROGRESS,
                        stage="provider",
                        message=item.get("message") or "Provider is still processing.",
                        payload=None,
                    )
                elif item_type == "reasoning":
                    if self._reasoning_debug_enabled() and item.get("text"):
                        yield MultiHopStreamEvent(
                            event_type=MultiHopStreamEventType.PROVIDER_REASONING,
                            stage="provider",
                            message="Streaming model reasoning.",
                            payload={"text": item.get("text")},
                        )
                    else:
                        yield MultiHopStreamEvent(
                            event_type=MultiHopStreamEventType.PROVIDER_PROGRESS,
                            stage="provider",
                            message="Model is reasoning over connected evidence.",
                            payload=None,
                        )
                elif item_type == "content":
                    yield MultiHopStreamEvent(
                        event_type=MultiHopStreamEventType.PROVIDER_CONTENT,
                        stage="provider",
                        message="Model is producing structured synthesis output.",
                        payload=None,
                    )
                elif item_type == "final":
                    final_output = item.get("output")
            if not isinstance(final_output, MultiHopSynthesisOutput):
                raise RecommendationProviderError(
                    "Multi-hop synthesis provider returned a malformed response, so the deterministic baseline was preserved."
                )
        except RecommendationProviderError as exc:
            result = MultiHopRecommendationResult(
                baseline_recommendation=baseline,
                eligibility_assessment=eligibility,
                evidence_gap_findings=evidence_gaps,
                component_benchmarks=component_benchmarks,
                connected_evidence_paths=connected_paths,
                synthesis_output=None,
                validation_result=None,
                final_recommendation=baseline,
                final_recommendation_mode=RecommendationMode.HYBRID_COMPONENT,
                outcome=MultiHopOutcome.PROVIDER_FAILURE_BASELINE_KEPT,
                acceptance_reason=str(exc),
                provider_metadata=None,
                run_metadata=MultiHopRunMetadata(self.execution_mode, False, True, eligibility.decision.value, eligibility.explicit_request, False),
            )
            yield MultiHopStreamEvent(
                event_type=MultiHopStreamEventType.FALLBACK_TRIGGERED,
                stage="fallback",
                message="Live synthesis failed; preserving baseline recommendation.",
                payload={"reason": str(exc)},
            )
            yield MultiHopStreamEvent(
                event_type=MultiHopStreamEventType.FINAL_RESULT,
                stage="final",
                message="Baseline recommendation preserved after provider failure.",
                payload={"multi_hop_result": result},
            )
            return
        except Exception as exc:
            result = MultiHopRecommendationResult(
                baseline_recommendation=baseline,
                eligibility_assessment=eligibility,
                evidence_gap_findings=evidence_gaps,
                component_benchmarks=component_benchmarks,
                connected_evidence_paths=connected_paths,
                synthesis_output=None,
                validation_result=None,
                final_recommendation=baseline,
                final_recommendation_mode=RecommendationMode.HYBRID_COMPONENT,
                outcome=MultiHopOutcome.PROVIDER_FAILURE_BASELINE_KEPT,
                acceptance_reason=f"Unexpected streaming failure: {exc}",
                provider_metadata=None,
                run_metadata=MultiHopRunMetadata(self.execution_mode, False, True, eligibility.decision.value, eligibility.explicit_request, False),
            )
            yield MultiHopStreamEvent(
                event_type=MultiHopStreamEventType.FALLBACK_TRIGGERED,
                stage="fallback",
                message="Live synthesis ended unexpectedly; preserving baseline recommendation.",
                payload={"reason": str(exc)},
            )
            yield MultiHopStreamEvent(
                event_type=MultiHopStreamEventType.FINAL_RESULT,
                stage="final",
                message="Baseline recommendation preserved after unexpected streaming failure.",
                payload={"multi_hop_result": result},
            )
            return

        yield MultiHopStreamEvent(
            event_type=MultiHopStreamEventType.VALIDATION_STARTED,
            stage="validation",
            message="Validating synthesized recommendation against deterministic constraints.",
            payload=None,
        )
        validation_result = validate_multi_hop_output(baseline, final_output.candidate, connected_paths)
        yield MultiHopStreamEvent(
            event_type=MultiHopStreamEventType.VALIDATION_COMPLETED,
            stage="validation",
            message=validation_result.summary,
            payload={"accepted": validation_result.accepted},
        )
        used_live = final_output.provider_metadata.provider_mode == ProviderMode.LIVE_READY
        if not validation_result.accepted or validation_result.normalized_candidate is None:
            result = MultiHopRecommendationResult(
                baseline_recommendation=baseline,
                eligibility_assessment=eligibility,
                evidence_gap_findings=evidence_gaps,
                component_benchmarks=component_benchmarks,
                connected_evidence_paths=connected_paths,
                synthesis_output=final_output,
                validation_result=validation_result,
                final_recommendation=baseline,
                final_recommendation_mode=RecommendationMode.HYBRID_COMPONENT,
                outcome=MultiHopOutcome.SYNTHESIZED_REJECTED_BASELINE_KEPT,
                acceptance_reason=validation_result.summary,
                provider_metadata=final_output.provider_metadata,
                run_metadata=MultiHopRunMetadata(self.execution_mode, used_live, True, eligibility.decision.value, eligibility.explicit_request, False),
            )
            yield MultiHopStreamEvent(
                event_type=MultiHopStreamEventType.FALLBACK_TRIGGERED,
                stage="fallback",
                message="Synthesized candidate failed validation; baseline recommendation preserved.",
                payload={"reason": validation_result.summary},
            )
            yield MultiHopStreamEvent(
                event_type=MultiHopStreamEventType.FINAL_RESULT,
                stage="final",
                message="Baseline recommendation preserved after validation failure.",
                payload={"multi_hop_result": result},
            )
            return

        final_package = merge_multi_hop_candidate(baseline, validation_result.normalized_candidate)
        result = MultiHopRecommendationResult(
            baseline_recommendation=baseline,
            eligibility_assessment=eligibility,
            evidence_gap_findings=evidence_gaps,
            component_benchmarks=component_benchmarks,
            connected_evidence_paths=connected_paths,
            synthesis_output=final_output,
            validation_result=validation_result,
            final_recommendation=final_package,
            final_recommendation_mode=validation_result.normalized_candidate.recommendation_mode,
            outcome=MultiHopOutcome.SYNTHESIZED_ACCEPTED,
            acceptance_reason="Validated multi-hop synthesis was accepted on top of the deterministic baseline.",
            provider_metadata=final_output.provider_metadata,
            run_metadata=MultiHopRunMetadata(self.execution_mode, used_live, True, eligibility.decision.value, eligibility.explicit_request, False),
        )
        yield MultiHopStreamEvent(
            event_type=MultiHopStreamEventType.FINAL_RESULT,
            stage="final",
            message="Validated multi-hop recommendation is ready.",
            payload={"multi_hop_result": result},
        )

    def generate_multi_hop_decision_ready_recommendation(self, request: MultiHopRecommendationRequest) -> MultiHopRecommendationResult:
        baseline = self.get_baseline_recommendation(request)
        eligibility = self.assess_multi_hop_eligibility(request, baseline)
        evidence_gaps = self.analyze_evidence_gaps(baseline)
        component_benchmarks = self.construct_component_benchmarks(request)
        connected_paths = self.build_connected_evidence_paths(component_benchmarks)

        if eligibility.decision == MultiHopEligibilityDecision.INACTIVE:
            return MultiHopRecommendationResult(
                baseline_recommendation=baseline,
                eligibility_assessment=eligibility,
                evidence_gap_findings=evidence_gaps,
                component_benchmarks=component_benchmarks,
                connected_evidence_paths=connected_paths,
                synthesis_output=None,
                validation_result=None,
                final_recommendation=baseline,
                final_recommendation_mode=RecommendationMode.DIRECT_ANALOG,
                outcome=MultiHopOutcome.INACTIVE_BASELINE_KEPT,
                acceptance_reason="Direct analog evidence is strong enough that multi-hop mode remained inactive.",
                provider_metadata=None,
                run_metadata=MultiHopRunMetadata(self.execution_mode, False, False, "inactive", False, False),
            )

        if eligibility.decision == MultiHopEligibilityDecision.SUGGEST_ONLY:
            return MultiHopRecommendationResult(
                baseline_recommendation=baseline,
                eligibility_assessment=eligibility,
                evidence_gap_findings=evidence_gaps,
                component_benchmarks=component_benchmarks,
                connected_evidence_paths=connected_paths,
                synthesis_output=None,
                validation_result=None,
                final_recommendation=baseline,
                final_recommendation_mode=RecommendationMode.DIRECT_ANALOG,
                outcome=MultiHopOutcome.SUGGESTED_NOT_RUN,
                acceptance_reason="Multi-hop evidence was surfaced as an option but was not auto-run at this reliability level.",
                provider_metadata=None,
                run_metadata=MultiHopRunMetadata(self.execution_mode, False, False, "suggested", False, True),
            )

        synthesis_output, provider_error = self.synthesize_multi_hop_recommendation(
            MultiHopSynthesisInput(
                baseline_recommendation=baseline,
                eligibility_assessment=eligibility,
                evidence_gap_findings=evidence_gaps,
                component_benchmarks=component_benchmarks,
                connected_evidence_paths=connected_paths,
                execution_mode=self.execution_mode,
                exploration_notes=request.exploration_notes,
            )
        )
        if synthesis_output is None:
            return MultiHopRecommendationResult(
                baseline_recommendation=baseline,
                eligibility_assessment=eligibility,
                evidence_gap_findings=evidence_gaps,
                component_benchmarks=component_benchmarks,
                connected_evidence_paths=connected_paths,
                synthesis_output=None,
                validation_result=None,
                final_recommendation=baseline,
                final_recommendation_mode=RecommendationMode.HYBRID_COMPONENT,
                outcome=MultiHopOutcome.PROVIDER_FAILURE_BASELINE_KEPT,
                acceptance_reason=provider_error or "Multi-hop synthesis provider failed, so the deterministic baseline was preserved.",
                provider_metadata=None,
                run_metadata=MultiHopRunMetadata(self.execution_mode, False, True, eligibility.decision.value, eligibility.explicit_request, False),
            )

        validation_result = validate_multi_hop_output(baseline, synthesis_output.candidate, connected_paths)
        used_live = synthesis_output.provider_metadata.provider_mode == ProviderMode.LIVE_READY
        if not validation_result.accepted or validation_result.normalized_candidate is None:
            return MultiHopRecommendationResult(
                baseline_recommendation=baseline,
                eligibility_assessment=eligibility,
                evidence_gap_findings=evidence_gaps,
                component_benchmarks=component_benchmarks,
                connected_evidence_paths=connected_paths,
                synthesis_output=synthesis_output,
                validation_result=validation_result,
                final_recommendation=baseline,
                final_recommendation_mode=RecommendationMode.HYBRID_COMPONENT,
                outcome=MultiHopOutcome.SYNTHESIZED_REJECTED_BASELINE_KEPT,
                acceptance_reason=validation_result.summary,
                provider_metadata=synthesis_output.provider_metadata,
                run_metadata=MultiHopRunMetadata(self.execution_mode, used_live, True, eligibility.decision.value, eligibility.explicit_request, False),
            )

        final_package = merge_multi_hop_candidate(baseline, validation_result.normalized_candidate)
        return MultiHopRecommendationResult(
            baseline_recommendation=baseline,
            eligibility_assessment=eligibility,
            evidence_gap_findings=evidence_gaps,
            component_benchmarks=component_benchmarks,
            connected_evidence_paths=connected_paths,
            synthesis_output=synthesis_output,
            validation_result=validation_result,
            final_recommendation=final_package,
            final_recommendation_mode=validation_result.normalized_candidate.recommendation_mode,
            outcome=MultiHopOutcome.SYNTHESIZED_ACCEPTED,
            acceptance_reason="Validated multi-hop synthesis was accepted on top of the deterministic baseline.",
            provider_metadata=synthesis_output.provider_metadata,
            run_metadata=MultiHopRunMetadata(self.execution_mode, used_live, True, eligibility.decision.value, eligibility.explicit_request, False),
        )
