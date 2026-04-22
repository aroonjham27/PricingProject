from __future__ import annotations

from pricing_foundation.commercial_recommendation import CommercialRecommendationPackage, CommercialRecommendationRequest, CommercialRecommendationService
from pricing_foundation.evaluator_optimizer import RecommendationEvaluatorOptimizerService
from pricing_foundation.evaluator_optimizer.contracts import FinalDecision
from pricing_foundation.multi_hop_recommendation import MultiHopRecommendationRequest, MultiHopRecommendationService, RecommendationMode
from pricing_foundation.pricing_engine.contracts import PricingRecommendationRequest, ReliabilityTier

from .contracts import (
    MultiHopSuggestionMetadata,
    NormalizedPricingAgentRequest,
    PricingAgentFinalMode,
    PricingAgentInputSource,
    PricingAgentMissingInformation,
    PricingAgentResult,
    PricingAgentRouteSelection,
    PricingAgentRoutingDecision,
)
from .parser import normalize_pricing_agent_request


class PricingAgentService:
    def __init__(
        self,
        commercial_service: CommercialRecommendationService | None = None,
        evaluator_optimizer_service: RecommendationEvaluatorOptimizerService | None = None,
        multi_hop_service: MultiHopRecommendationService | None = None,
    ) -> None:
        self.commercial_service = commercial_service or CommercialRecommendationService()
        self.evaluator_optimizer_service = evaluator_optimizer_service or RecommendationEvaluatorOptimizerService(
            commercial_service=self.commercial_service
        )
        self.multi_hop_service = multi_hop_service or MultiHopRecommendationService(
            commercial_service=self.commercial_service
        )

    def parse_and_normalize_request(
        self,
        raw_request,
    ) -> NormalizedPricingAgentRequest:
        return normalize_pricing_agent_request(raw_request)

    def handle_missing_information(
        self,
        normalized_request: NormalizedPricingAgentRequest,
    ) -> PricingAgentMissingInformation | None:
        if not normalized_request.missing_required_fields:
            return None
        guidance = [
            "Provide the missing core commercial fields before requesting a full recommendation.",
        ]
        if "scale_driver" in normalized_request.missing_required_fields:
            guidance.append("Add at least one scale driver: annual_transactions or user_count.")
        return PricingAgentMissingInformation(
            missing_required_fields=list(normalized_request.missing_required_fields),
            insufficient_input=True,
            suggested_next_fields=list(normalized_request.missing_required_fields),
            guidance=guidance,
        )

    def determine_execution_path(
        self,
        normalized_request: NormalizedPricingAgentRequest,
        baseline_recommendation: CommercialRecommendationPackage | None,
    ) -> tuple[PricingAgentRouteSelection, MultiHopSuggestionMetadata | None]:
        if normalized_request.commercial_request is None or baseline_recommendation is None:
            return (
                PricingAgentRouteSelection(
                    decision=PricingAgentRoutingDecision.INSUFFICIENT_INPUT,
                    reasons=["A full pricing run could not start because critical commercial facts are still missing."],
                ),
                None,
            )

        reliability = baseline_recommendation.reliability
        reasons: list[str] = []
        suggestion: MultiHopSuggestionMetadata | None = None

        if normalized_request.creative_pricing_requested or normalized_request.multi_hop_override_requested:
            reasons.append("Creative or explicit multi-hop pricing was requested, so bounded multi-hop evidence mode was selected.")
            return (
                PricingAgentRouteSelection(
                    decision=PricingAgentRoutingDecision.MULTI_HOP_RECOMMENDATION,
                    reasons=reasons,
                    used_multi_hop=True,
                    exploratory=True,
                ),
                None,
            )

        if reliability.tier == ReliabilityTier.LOW and reliability.score < 60:
            reasons.append("Reliability is below the automatic multi-hop threshold, so connected evidence mode was auto-triggered.")
            return (
                PricingAgentRouteSelection(
                    decision=PricingAgentRoutingDecision.MULTI_HOP_RECOMMENDATION,
                    reasons=reasons,
                    used_multi_hop=True,
                ),
                None,
            )

        if normalized_request.live_optimization_requested:
            reasons.append("Live evaluator-optimizer review was explicitly requested.")
            return (
                PricingAgentRouteSelection(
                    decision=PricingAgentRoutingDecision.LIVE_OPTIMIZED_RECOMMENDATION,
                    reasons=reasons,
                    used_live_optimization=True,
                ),
                None,
            )

        if 60 <= reliability.score < 80:
            suggestion = MultiHopSuggestionMetadata(
                suggested=True,
                reasons=["Reliability is moderate, so multi-hop evidence is available as an optional exploratory extension."],
            )

        reasons.append("Direct recommendation path was selected because baseline evidence is sufficient and no special routing override applied.")
        return (
            PricingAgentRouteSelection(
                decision=PricingAgentRoutingDecision.DIRECT_RECOMMENDATION,
                reasons=reasons,
            ),
            suggestion,
        )

    def _map_final_mode(
        self,
        route_selection: PricingAgentRouteSelection,
        evaluator_result,
        multi_hop_result,
    ) -> PricingAgentFinalMode:
        if route_selection.decision == PricingAgentRoutingDecision.INSUFFICIENT_INPUT:
            return PricingAgentFinalMode.INSUFFICIENT_INPUT
        if route_selection.decision == PricingAgentRoutingDecision.LIVE_OPTIMIZED_RECOMMENDATION:
            if evaluator_result is not None and evaluator_result.final_decision == FinalDecision.OPTIMIZED_ACCEPTED:
                return PricingAgentFinalMode.OPTIMIZED_DIRECT
            return PricingAgentFinalMode.DIRECT_ANALOG
        if route_selection.decision == PricingAgentRoutingDecision.MULTI_HOP_RECOMMENDATION and multi_hop_result is not None:
            if multi_hop_result.final_recommendation_mode == RecommendationMode.HYBRID_COMPONENT:
                return PricingAgentFinalMode.HYBRID_COMPONENT
            return PricingAgentFinalMode.MULTI_HOP_INFERRED
        return PricingAgentFinalMode.DIRECT_ANALOG

    def _build_result(
        self,
        normalized_request: NormalizedPricingAgentRequest,
        route_selection: PricingAgentRouteSelection,
        missing_information: PricingAgentMissingInformation | None,
        baseline_recommendation: CommercialRecommendationPackage | None,
        evaluator_optimizer_result=None,
        multi_hop_result=None,
        final_recommendation: CommercialRecommendationPackage | None = None,
        multi_hop_suggestion: MultiHopSuggestionMetadata | None = None,
        trace_notes: list[str] | None = None,
    ) -> PricingAgentResult:
        final_package = final_recommendation
        if final_package is None:
            final_package = baseline_recommendation
        final_mode = self._map_final_mode(route_selection, evaluator_optimizer_result, multi_hop_result)
        return PricingAgentResult(
            normalized_request=normalized_request,
            routing_decision=route_selection,
            missing_information=missing_information,
            baseline_recommendation=baseline_recommendation,
            evaluator_optimizer_result=evaluator_optimizer_result,
            multi_hop_result=multi_hop_result,
            final_recommendation=final_package,
            final_recommendation_mode=final_mode,
            reliability_tier=final_package.reliability.tier.value if final_package is not None else None,
            reliability_score=final_package.reliability.score if final_package is not None else None,
            escalation_required=final_package.escalation_guidance.escalation_required if final_package is not None else None,
            approval_recommended=final_package.escalation_guidance.approval_recommended if final_package is not None else None,
            multi_hop_suggestion=multi_hop_suggestion,
            trace_notes=trace_notes or [],
        )

    def orchestrate_pricing_workflow(
        self,
        raw_request,
    ) -> PricingAgentResult:
        normalized_request = self.parse_and_normalize_request(raw_request)
        missing_information = self.handle_missing_information(normalized_request)
        if missing_information is not None or normalized_request.commercial_request is None:
            return self._build_result(
                normalized_request=normalized_request,
                route_selection=PricingAgentRouteSelection(
                    decision=PricingAgentRoutingDecision.INSUFFICIENT_INPUT,
                    reasons=["The request is missing required commercial facts for a safe full recommendation."],
                ),
                missing_information=missing_information,
                baseline_recommendation=None,
                trace_notes=["Pricing agent stopped before pricing execution because the request remained incomplete."],
            )

        baseline = self.commercial_service.generate_decision_ready_recommendation(normalized_request.commercial_request)
        route_selection, multi_hop_suggestion = self.determine_execution_path(normalized_request, baseline)

        if route_selection.decision == PricingAgentRoutingDecision.DIRECT_RECOMMENDATION:
            trace_notes = ["Module 6 deterministic recommendation package was used as the final result."]
            if multi_hop_suggestion is not None:
                trace_notes.append("Module 8 was not run automatically, but multi-hop evidence was surfaced as an optional next step.")
            return self._build_result(
                normalized_request=normalized_request,
                route_selection=route_selection,
                missing_information=None,
                baseline_recommendation=baseline,
                final_recommendation=baseline,
                multi_hop_suggestion=multi_hop_suggestion,
                trace_notes=trace_notes,
            )

        if route_selection.decision == PricingAgentRoutingDecision.LIVE_OPTIMIZED_RECOMMENDATION:
            evaluator_result = self.evaluator_optimizer_service.run_evaluator_optimizer_loop(
                normalized_request.commercial_request
            )
            trace_notes = [
                "Module 6 produced the baseline recommendation.",
                "Module 7.5 evaluator-optimizer reviewed the baseline and returned the final accepted recommendation.",
            ]
            return self._build_result(
                normalized_request=normalized_request,
                route_selection=route_selection,
                missing_information=None,
                baseline_recommendation=baseline,
                evaluator_optimizer_result=evaluator_result,
                final_recommendation=evaluator_result.final_recommendation,
                trace_notes=trace_notes,
            )

        multi_hop_request = MultiHopRecommendationRequest(
            commercial_request=normalized_request.commercial_request,
            creative_pricing_requested=normalized_request.creative_pricing_requested,
            multi_hop_override_requested=normalized_request.multi_hop_override_requested,
            exploration_notes=normalized_request.exploration_notes,
        )
        multi_hop_result = self.multi_hop_service.generate_multi_hop_decision_ready_recommendation(multi_hop_request)
        trace_notes = [
            "Module 6 produced the baseline recommendation.",
            "Module 8 constructed bounded evidence neighborhoods and returned the final accepted multi-hop result.",
        ]
        return self._build_result(
            normalized_request=normalized_request,
            route_selection=route_selection,
            missing_information=None,
            baseline_recommendation=baseline,
            multi_hop_result=multi_hop_result,
            final_recommendation=multi_hop_result.final_recommendation,
            trace_notes=trace_notes,
        )

    def produce_decision_ready_output(self, raw_request) -> PricingAgentResult:
        return self.orchestrate_pricing_workflow(raw_request)

    def run_pricing_agent(self, raw_request) -> PricingAgentResult:
        return self.orchestrate_pricing_workflow(raw_request)

    def run_structured_pricing_agent(self, raw_request: PricingRecommendationRequest | CommercialRecommendationRequest | dict) -> PricingAgentResult:
        return self.orchestrate_pricing_workflow(raw_request)

    def run_nl_pricing_agent(self, raw_request: str) -> PricingAgentResult:
        return self.orchestrate_pricing_workflow(raw_request)
