from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from pricing_foundation import COMMERCIAL_SCENARIOS, to_serializable
from pricing_foundation.commercial_recommendation import CommercialRecommendationRequest, CommercialRecommendationService
from pricing_foundation.commercial_recommendation.contracts import EscalationGuidance
from pricing_foundation.evaluator_optimizer import (
    EvaluationFinding,
    EvaluatorDisposition,
    FakeRecommendationLLMProvider,
    FinalDecision,
    OptimizedRecommendationCandidate,
    OptimizerOutput,
    ProviderMetadata,
    ProviderMode,
    RecommendationEvaluatorOptimizerService,
    StubRecommendationLLMProvider,
    ValidationStatus,
    load_llm_provider_config,
)
from pricing_foundation.pricing_engine import SCENARIO_FIXTURES
from pricing_foundation.pricing_engine.contracts import PricePoint


class StubCommercialService:
    def __init__(self, baseline_package):
        self.baseline_package = baseline_package

    def generate_decision_ready_recommendation(self, _request):
        return self.baseline_package


def build_baseline_package(name: str):
    return CommercialRecommendationService().generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS[name])


def test_baseline_approved_preserves_module6_package_cleanly():
    service = RecommendationEvaluatorOptimizerService(
        provider=FakeRecommendationLLMProvider(),
        execution_mode="offline_fake",
    )

    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["enterprise_value_max"])

    assert result.final_decision == FinalDecision.BASELINE_ACCEPTED
    assert result.optimizer_output is None
    assert result.validation_result is None
    assert result.final_recommendation == result.baseline_recommendation
    assert result.evaluator_output is not None
    assert result.evaluator_output.disposition == EvaluatorDisposition.APPROVE_BASELINE


def test_valid_optimization_is_accepted_after_validation():
    baseline = build_baseline_package("smb_balanced")
    improved_candidate = OptimizedRecommendationCandidate(
        recommended_price=baseline.recommendation_choice.recommended_price,
        recommendation_strength=baseline.recommendation_choice.recommendation_strength,
        term_package=replace(
            baseline.term_recommendation,
            notes=list(baseline.term_recommendation.notes) + ["Optimizer added a clearer commercial explanation note."],
        ),
        negotiation_levers=baseline.negotiation_levers,
        rationale=list(baseline.rationale) + ["Optimizer clarified the recommendation framing without changing benchmark facts."],
        caveats=baseline.caveats,
        escalation_required=baseline.escalation_guidance.escalation_required,
        approval_recommended=baseline.escalation_guidance.approval_recommended,
        escalation_reasons=baseline.escalation_guidance.reasons,
        suggested_actions=baseline.escalation_guidance.suggested_actions,
    )
    provider = StubRecommendationLLMProvider(
        evaluate_response=lambda _: _make_evaluator_output(should_optimize=True),
        optimize_response=lambda _: OptimizerOutput(
            summary="Valid refined candidate.",
            candidate=improved_candidate,
            provider_metadata=ProviderMetadata(provider_name="test_stub", provider_mode=ProviderMode.STUB),
        ),
    )

    result = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub").run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"])

    assert result.final_decision == FinalDecision.OPTIMIZED_ACCEPTED
    assert result.validation_result is not None
    assert result.validation_result.status == ValidationStatus.PASSED
    assert result.final_recommendation.rationale[-1] == "Optimizer clarified the recommendation framing without changing benchmark facts."
    assert result.final_recommendation != result.baseline_recommendation


def test_invalid_optimization_is_rejected_and_baseline_is_kept():
    baseline = build_baseline_package("smb_balanced")
    invalid_candidate = OptimizedRecommendationCandidate(
        recommended_price=PricePoint(
            annualized_value=baseline.recommendation_choice.benchmark_ceiling_price.annualized_value * 1.2,
            implementation_fee=baseline.recommendation_choice.benchmark_ceiling_price.implementation_fee,
            total_contract_value=baseline.recommendation_choice.benchmark_ceiling_price.total_contract_value * 1.2,
        ),
        recommendation_strength="firm",
        term_package=baseline.term_recommendation,
        negotiation_levers=baseline.negotiation_levers,
        rationale=baseline.rationale,
        caveats=baseline.caveats,
        escalation_required=baseline.escalation_guidance.escalation_required,
        approval_recommended=baseline.escalation_guidance.approval_recommended,
        escalation_reasons=baseline.escalation_guidance.reasons,
        suggested_actions=baseline.escalation_guidance.suggested_actions,
    )
    provider = StubRecommendationLLMProvider(
        evaluate_response=lambda _: _make_evaluator_output(should_optimize=True),
        optimize_response=lambda _: OptimizerOutput(
            summary="Invalid out-of-bounds candidate.",
            candidate=invalid_candidate,
            provider_metadata=ProviderMetadata(provider_name="test_stub", provider_mode=ProviderMode.STUB),
        ),
    )

    result = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub").run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"])

    assert result.final_decision == FinalDecision.OPTIMIZED_REJECTED_BASELINE_KEPT
    assert result.final_recommendation == result.baseline_recommendation
    assert result.validation_result is not None
    assert any(issue.code == "outside_benchmark_bounds" for issue in result.validation_result.issues)


def test_hard_constraints_cannot_be_overridden_by_optimizer():
    constrained_request = COMMERCIAL_SCENARIOS["constrained_fixed_term_and_support"]
    baseline = build_baseline_package("constrained_fixed_term_and_support")
    violating_candidate = OptimizedRecommendationCandidate(
        recommended_price=baseline.recommendation_choice.recommended_price,
        recommendation_strength=baseline.recommendation_choice.recommendation_strength,
        term_package=replace(
            baseline.term_recommendation,
            recommended_contract_length_months=36,
            recommended_support_tier="enterprise",
            implementation_fee_guidance=(baseline.term_recommendation.implementation_fee_guidance or 0.0) + 5000.0,
        ),
        negotiation_levers=baseline.negotiation_levers,
        rationale=baseline.rationale,
        caveats=baseline.caveats,
        escalation_required=baseline.escalation_guidance.escalation_required,
        approval_recommended=baseline.escalation_guidance.approval_recommended,
        escalation_reasons=baseline.escalation_guidance.reasons,
        suggested_actions=baseline.escalation_guidance.suggested_actions,
    )
    provider = StubRecommendationLLMProvider(
        evaluate_response=lambda _: _make_evaluator_output(should_optimize=True),
        optimize_response=lambda _: OptimizerOutput(
            summary="Constraint-violating candidate.",
            candidate=violating_candidate,
            provider_metadata=ProviderMetadata(provider_name="test_stub", provider_mode=ProviderMode.STUB),
        ),
    )

    result = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub").run_evaluator_optimizer_loop(constrained_request)

    issue_codes = {issue.code for issue in result.validation_result.issues}
    assert result.final_decision == FinalDecision.OPTIMIZED_REJECTED_BASELINE_KEPT
    assert {"fixed_term_violation", "fixed_support_violation", "implementation_scope_violation"} <= issue_codes


def test_escalation_cannot_be_improperly_softened_by_optimizer():
    mid_market_request = CommercialRecommendationRequest(deal_request=SCENARIO_FIXTURES["mid_market_net_new_competitor"])
    baseline = CommercialRecommendationService().generate_decision_ready_recommendation(mid_market_request)
    escalated_baseline = replace(
        baseline,
        escalation_guidance=EscalationGuidance(
            escalation_required=True,
            approval_recommended=True,
            reasons=["Baseline reliability is too weak for direct use."],
            suggested_actions=["Escalate for pricing review."],
        ),
    )
    provider = StubRecommendationLLMProvider(
        evaluate_response=lambda _: _make_evaluator_output(should_optimize=True),
        optimize_response=lambda _: OptimizerOutput(
            summary="Candidate that improperly softens escalation.",
            candidate=OptimizedRecommendationCandidate(
                recommended_price=escalated_baseline.recommendation_choice.recommended_price,
                recommendation_strength=escalated_baseline.recommendation_choice.recommendation_strength,
                term_package=escalated_baseline.term_recommendation,
                negotiation_levers=escalated_baseline.negotiation_levers,
                rationale=escalated_baseline.rationale,
                caveats=escalated_baseline.caveats,
                escalation_required=False,
                approval_recommended=False,
                escalation_reasons=[],
                suggested_actions=[],
            ),
            provider_metadata=ProviderMetadata(provider_name="test_stub", provider_mode=ProviderMode.STUB),
        ),
    )
    service = RecommendationEvaluatorOptimizerService(
        commercial_service=StubCommercialService(escalated_baseline),
        provider=provider,
        execution_mode="offline_stub",
    )

    result = service.run_evaluator_optimizer_loop(mid_market_request)

    assert result.final_decision == FinalDecision.OPTIMIZED_REJECTED_BASELINE_KEPT
    assert any(issue.code == "escalation_softened" for issue in result.validation_result.issues)
    assert any(issue.code == "approval_softened" for issue in result.validation_result.issues)


def test_malformed_provider_response_preserves_baseline_gracefully():
    provider = StubRecommendationLLMProvider(
        evaluate_response={"unexpected": "shape"},
        optimize_response=None,
    )

    result = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub").run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"])

    assert result.final_decision == FinalDecision.PROVIDER_FAILURE_BASELINE_KEPT
    assert result.final_recommendation == result.baseline_recommendation
    assert result.evaluator_output is None


def test_final_result_is_typed_and_serializable():
    service = RecommendationEvaluatorOptimizerService(provider=FakeRecommendationLLMProvider(), execution_mode="offline_fake")
    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"])
    payload = to_serializable(result)

    assert payload["final_decision"] in {
        FinalDecision.BASELINE_ACCEPTED.value,
        FinalDecision.OPTIMIZED_ACCEPTED.value,
        FinalDecision.OPTIMIZED_REJECTED_BASELINE_KEPT.value,
        FinalDecision.PROVIDER_FAILURE_BASELINE_KEPT.value,
    }
    assert "baseline_recommendation" in payload
    assert "final_recommendation" in payload
    assert "run_metadata" in payload


def test_offline_mode_and_config_work_without_api_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_BASE_URL", raising=False)
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    monkeypatch.delenv("LLM_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("LLM_MAX_RETRIES", raising=False)

    missing_env = Path(__file__).resolve().parents[1] / ".tmp" / "missing.env"
    config = load_llm_provider_config(env_path=missing_env)
    service = RecommendationEvaluatorOptimizerService(provider=FakeRecommendationLLMProvider(), execution_mode="offline_fake")
    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["enterprise_value_max"])

    assert config.openrouter_api_key is None
    assert config.openrouter_model == "z-ai/glm-5.1"
    assert result.run_metadata.used_live_provider is False
    assert result.evaluator_provider_metadata.provider_mode == ProviderMode.FAKE


def _make_evaluator_output(should_optimize: bool):
    return replace(
        _base_evaluator_output(),
        disposition=EvaluatorDisposition.OPTIMIZE if should_optimize else EvaluatorDisposition.APPROVE_BASELINE,
        should_optimize=should_optimize,
    )


def _base_evaluator_output():
    return replace(
        _fresh_evaluator_output(),
        findings=[
            EvaluationFinding(
                category="pricing_coherence",
                score=75.0,
                assessment="mixed",
                summary="The deterministic baseline is usable and traceable.",
            )
        ],
    )


def _fresh_evaluator_output():
    from pricing_foundation.evaluator_optimizer.contracts import EvaluatorOutput

    return EvaluatorOutput(
        disposition=EvaluatorDisposition.OPTIMIZE,
        should_optimize=True,
        overall_summary="Optimizer pass requested.",
        findings=[],
        strengths=["Deterministic baseline is available."],
        weaknesses=["Recommendation framing can improve."],
        suggested_improvements=["Refine the package without changing benchmark facts."],
        provider_metadata=ProviderMetadata(provider_name="test_stub", provider_mode=ProviderMode.STUB),
    )
