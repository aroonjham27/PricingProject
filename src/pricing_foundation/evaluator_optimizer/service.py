from __future__ import annotations

from dataclasses import replace

from pricing_foundation.commercial_recommendation import CommercialRecommendationRequest, CommercialRecommendationService
from pricing_foundation.commercial_recommendation.contracts import CommercialRecommendationPackage, EscalationGuidance

from .contracts import (
    EvaluatorInput,
    EvaluatorOptimizerResult,
    EvaluatorOutput,
    FinalDecision,
    OptimizedRecommendationCandidate,
    OptimizedOutputValidationResult,
    OptimizerInput,
    OptimizerOutput,
    ProviderMetadata,
    ProviderMode,
    RunMetadata,
)
from .providers import (
    FakeRecommendationLLMProvider,
    RecommendationLLMProvider,
    RecommendationProviderError,
)
from .validation import validate_optimized_output


class RecommendationEvaluatorOptimizerService:
    def __init__(
        self,
        commercial_service: CommercialRecommendationService | None = None,
        provider: RecommendationLLMProvider | None = None,
        execution_mode: str = "offline_fake",
    ) -> None:
        self.commercial_service = commercial_service or CommercialRecommendationService()
        self.provider = provider or FakeRecommendationLLMProvider()
        self.execution_mode = execution_mode

    def get_baseline_recommendation(
        self,
        commercial_request: CommercialRecommendationRequest,
    ) -> CommercialRecommendationPackage:
        return self.commercial_service.generate_decision_ready_recommendation(commercial_request)

    def evaluate_recommendation(
        self,
        baseline_recommendation: CommercialRecommendationPackage,
    ) -> tuple[EvaluatorOutput | None, str | None]:
        try:
            response = self.provider.evaluate(
                EvaluatorInput(
                    baseline_recommendation=baseline_recommendation,
                    execution_mode=self.execution_mode,
                )
            )
        except RecommendationProviderError as exc:
            return None, str(exc)
        if isinstance(response, EvaluatorOutput):
            return response, None
        return None, "Evaluator provider returned a malformed response, so the deterministic baseline was preserved."

    def optimize_recommendation(
        self,
        baseline_recommendation: CommercialRecommendationPackage,
        evaluator_output: EvaluatorOutput,
    ) -> tuple[OptimizerOutput | None, str | None]:
        try:
            response = self.provider.optimize(
                OptimizerInput(
                    baseline_recommendation=baseline_recommendation,
                    evaluator_output=evaluator_output,
                    execution_mode=self.execution_mode,
                )
            )
        except RecommendationProviderError as exc:
            return None, str(exc)
        if isinstance(response, OptimizerOutput):
            return response, None
        return None, "Optimizer provider returned a malformed response, so the deterministic baseline was preserved."

    def validate_optimized_output(
        self,
        baseline_recommendation: CommercialRecommendationPackage,
        optimizer_output: OptimizerOutput | None,
    ) -> OptimizedOutputValidationResult:
        candidate = optimizer_output.candidate if optimizer_output is not None else None
        return validate_optimized_output(
            baseline_recommendation=baseline_recommendation,
            candidate=candidate,
        )

    def _merge_candidate(
        self,
        baseline_recommendation: CommercialRecommendationPackage,
        candidate: OptimizedRecommendationCandidate,
    ) -> CommercialRecommendationPackage:
        baseline_choice = baseline_recommendation.recommendation_choice
        baseline_term = baseline_recommendation.term_recommendation
        baseline_escalation = baseline_recommendation.escalation_guidance

        merged_choice = replace(
            baseline_choice,
            recommended_price=candidate.recommended_price or baseline_choice.recommended_price,
            recommendation_strength=candidate.recommendation_strength or baseline_choice.recommendation_strength,
        )
        merged_term = candidate.term_package or baseline_term
        merged_levers = candidate.negotiation_levers if candidate.negotiation_levers is not None else baseline_recommendation.negotiation_levers

        escalation_required = baseline_escalation.escalation_required or bool(candidate.escalation_required)
        approval_recommended = baseline_escalation.approval_recommended or bool(candidate.approval_recommended)
        merged_reasons = list(dict.fromkeys(baseline_escalation.reasons + list(candidate.escalation_reasons)))
        merged_actions = list(dict.fromkeys(baseline_escalation.suggested_actions + list(candidate.suggested_actions)))
        merged_escalation = EscalationGuidance(
            escalation_required=escalation_required,
            approval_recommended=approval_recommended,
            reasons=merged_reasons,
            suggested_actions=merged_actions,
        )

        rationale = candidate.rationale if candidate.rationale is not None else baseline_recommendation.rationale
        caveats = candidate.caveats if candidate.caveats is not None else baseline_recommendation.caveats

        return replace(
            baseline_recommendation,
            recommendation_choice=merged_choice,
            term_recommendation=merged_term,
            negotiation_levers=merged_levers,
            escalation_guidance=merged_escalation,
            rationale=rationale,
            caveats=caveats,
        )

    def return_traceable_final_result(
        self,
        baseline_recommendation: CommercialRecommendationPackage,
        evaluator_output: EvaluatorOutput | None,
        optimizer_output: OptimizerOutput | None,
        validation_result: OptimizedOutputValidationResult | None,
        final_recommendation: CommercialRecommendationPackage,
        final_decision: FinalDecision,
        acceptance_reason: str,
    ) -> EvaluatorOptimizerResult:
        used_live_provider = any(
            metadata is not None and metadata.provider_mode == ProviderMode.LIVE_READY
            for metadata in [
                evaluator_output.provider_metadata if evaluator_output is not None else None,
                optimizer_output.provider_metadata if optimizer_output is not None else None,
            ]
        )
        return EvaluatorOptimizerResult(
            baseline_recommendation=baseline_recommendation,
            evaluator_output=evaluator_output,
            optimizer_output=optimizer_output,
            validation_result=validation_result,
            final_recommendation=final_recommendation,
            final_decision=final_decision,
            acceptance_reason=acceptance_reason,
            evaluator_provider_metadata=evaluator_output.provider_metadata if evaluator_output is not None else None,
            optimizer_provider_metadata=optimizer_output.provider_metadata if optimizer_output is not None else None,
            run_metadata=RunMetadata(
                execution_mode=self.execution_mode,
                used_live_provider=used_live_provider,
                optimization_attempted=optimizer_output is not None,
                baseline_preserved=final_recommendation == baseline_recommendation,
            ),
        )

    def run_evaluator_optimizer_loop(
        self,
        commercial_request: CommercialRecommendationRequest,
    ) -> EvaluatorOptimizerResult:
        baseline = self.get_baseline_recommendation(commercial_request)
        evaluator_output, evaluator_error = self.evaluate_recommendation(baseline)

        if evaluator_output is None:
            return self.return_traceable_final_result(
                baseline_recommendation=baseline,
                evaluator_output=None,
                optimizer_output=None,
                validation_result=None,
                final_recommendation=baseline,
                final_decision=FinalDecision.PROVIDER_FAILURE_BASELINE_KEPT,
                acceptance_reason=evaluator_error or "Evaluator provider returned a malformed response, so the deterministic baseline was preserved.",
            )

        if not evaluator_output.should_optimize:
            return self.return_traceable_final_result(
                baseline_recommendation=baseline,
                evaluator_output=evaluator_output,
                optimizer_output=None,
                validation_result=None,
                final_recommendation=baseline,
                final_decision=FinalDecision.BASELINE_ACCEPTED,
                acceptance_reason="Evaluator approved the deterministic baseline without requesting optimization.",
            )

        optimizer_output, optimizer_error = self.optimize_recommendation(baseline, evaluator_output)
        if optimizer_output is None:
            return self.return_traceable_final_result(
                baseline_recommendation=baseline,
                evaluator_output=evaluator_output,
                optimizer_output=None,
                validation_result=None,
                final_recommendation=baseline,
                final_decision=FinalDecision.PROVIDER_FAILURE_BASELINE_KEPT,
                acceptance_reason=optimizer_error or "Optimizer provider returned a malformed response, so the deterministic baseline was preserved.",
            )

        validation_result = self.validate_optimized_output(baseline, optimizer_output)
        if any(issue.code == "no_effective_change" for issue in validation_result.issues):
            return self.return_traceable_final_result(
                baseline_recommendation=baseline,
                evaluator_output=evaluator_output,
                optimizer_output=optimizer_output,
                validation_result=validation_result,
                final_recommendation=baseline,
                final_decision=FinalDecision.OPTIMIZED_REJECTED_BASELINE_KEPT,
                acceptance_reason="Optimizer candidate did not materially improve the deterministic baseline, so baseline was kept.",
            )
        if not validation_result.accepted or validation_result.normalized_candidate is None:
            return self.return_traceable_final_result(
                baseline_recommendation=baseline,
                evaluator_output=evaluator_output,
                optimizer_output=optimizer_output,
                validation_result=validation_result,
                final_recommendation=baseline,
                final_decision=FinalDecision.OPTIMIZED_REJECTED_BASELINE_KEPT,
                acceptance_reason=validation_result.summary,
            )

        optimized_package = self._merge_candidate(baseline, validation_result.normalized_candidate)
        return self.return_traceable_final_result(
            baseline_recommendation=baseline,
            evaluator_output=evaluator_output,
            optimizer_output=optimizer_output,
            validation_result=validation_result,
            final_recommendation=optimized_package,
            final_decision=FinalDecision.OPTIMIZED_ACCEPTED,
            acceptance_reason="Validated optimization was accepted on top of the deterministic baseline.",
        )
