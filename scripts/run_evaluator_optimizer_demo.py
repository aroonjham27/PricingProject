from __future__ import annotations

import json
from dataclasses import replace

from pricing_foundation import COMMERCIAL_SCENARIOS, RecommendationEvaluatorOptimizerService, to_serializable
from pricing_foundation.commercial_recommendation import CommercialRecommendationService
from pricing_foundation.evaluator_optimizer import (
    EvaluationFinding,
    EvaluatorDisposition,
    EvaluatorOutput,
    OptimizedRecommendationCandidate,
    OptimizerOutput,
    ProviderMetadata,
    ProviderMode,
    StubRecommendationLLMProvider,
)


def build_valid_optimization_provider():
    commercial_service = CommercialRecommendationService()
    baseline = commercial_service.generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS["smb_balanced"])

    def evaluate_response(_):
        return EvaluatorOutput(
            disposition=EvaluatorDisposition.OPTIMIZE,
            should_optimize=True,
            overall_summary="Baseline is usable, but explanation and term framing can be tightened.",
            findings=[
                EvaluationFinding(
                    category="explanation_quality",
                    score=72.0,
                    assessment="adequate",
                    summary="Rationale is correct but could be more decision-oriented.",
                )
            ],
            strengths=["Deterministic benchmark support is strong."],
            weaknesses=["Recommendation framing could be tighter."],
            suggested_improvements=["Keep the same benchmark-backed price, but clarify the recommendation package."],
            provider_metadata=ProviderMetadata(
                provider_name="demo_stub_provider",
                provider_mode=ProviderMode.STUB,
            ),
        )

    optimized_term = replace(
        baseline.term_recommendation,
        notes=list(baseline.term_recommendation.notes) + ["Optimization demo added a clearer note without changing benchmark-backed term structure."],
    )
    optimized_candidate = OptimizedRecommendationCandidate(
        recommended_price=baseline.recommendation_choice.recommended_price,
        recommendation_strength=baseline.recommendation_choice.recommendation_strength,
        term_package=optimized_term,
        negotiation_levers=baseline.negotiation_levers,
        rationale=list(baseline.rationale) + ["Optimization demo preserved the baseline price while improving recommendation framing."],
        caveats=baseline.caveats,
        escalation_required=baseline.escalation_guidance.escalation_required,
        approval_recommended=baseline.escalation_guidance.approval_recommended,
        escalation_reasons=baseline.escalation_guidance.reasons,
        suggested_actions=baseline.escalation_guidance.suggested_actions,
    )

    def optimize_response(_):
        return OptimizerOutput(
            summary="Returned a safe optimized candidate that preserves deterministic pricing.",
            candidate=optimized_candidate,
            provider_metadata=ProviderMetadata(
                provider_name="demo_stub_provider",
                provider_mode=ProviderMode.STUB,
            ),
        )

    return StubRecommendationLLMProvider(
        evaluate_response=evaluate_response,
        optimize_response=optimize_response,
    )


def main() -> None:
    baseline_service = RecommendationEvaluatorOptimizerService()
    optimized_service = RecommendationEvaluatorOptimizerService(provider=build_valid_optimization_provider(), execution_mode="offline_stub")

    runs = {
        "baseline_approved": baseline_service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["enterprise_value_max"]),
        "optimized_candidate_accepted": optimized_service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"]),
    }

    print(json.dumps(to_serializable(runs), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
