from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from pricing_foundation import COMMERCIAL_SCENARIOS, to_serializable
from pricing_foundation.commercial_recommendation import CommercialRecommendationRequest, CommercialRecommendationService
from pricing_foundation.commercial_recommendation.contracts import EscalationGuidance
from pricing_foundation.evaluator_optimizer import (
    EvaluationFinding,
    EvaluatorDisposition,
    FinalDecision,
    OptimizedRecommendationCandidate,
    OptimizerOutput,
    ProviderMetadata,
    ProviderMode,
    RecommendationEvaluatorOptimizerService,
    ValidationStatus,
    load_llm_provider_config,
)
from pricing_foundation.evaluator_optimizer.contracts import EvaluatorOutput
from pricing_foundation.pricing_engine import SCENARIO_FIXTURES
from pricing_foundation.pricing_engine.contracts import PricePoint


class TrackingStubProvider:
    def __init__(self, evaluate_response, optimize_response=None):
        self.evaluate_response = evaluate_response
        self.optimize_response = optimize_response
        self.evaluate_calls = 0
        self.optimize_calls = 0

    def evaluate(self, evaluator_input):
        self.evaluate_calls += 1
        if callable(self.evaluate_response):
            return self.evaluate_response(evaluator_input)
        return self.evaluate_response

    def optimize(self, optimizer_input):
        self.optimize_calls += 1
        if callable(self.optimize_response):
            return self.optimize_response(optimizer_input)
        return self.optimize_response


class StubCommercialService:
    def __init__(self, baseline_package):
        self.baseline_package = baseline_package

    def generate_decision_ready_recommendation(self, _request):
        return self.baseline_package


def build_baseline(name: str):
    return CommercialRecommendationService().generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS[name])


def make_evaluator_output(should_optimize: bool) -> EvaluatorOutput:
    return EvaluatorOutput(
        disposition=EvaluatorDisposition.OPTIMIZE if should_optimize else EvaluatorDisposition.APPROVE_BASELINE,
        should_optimize=should_optimize,
        overall_summary="Optimization requested." if should_optimize else "Baseline is acceptable as-is.",
        findings=[
            EvaluationFinding(
                category="traceability",
                score=80.0,
                assessment="strong",
                summary="The baseline package is structured and traceable.",
            )
        ],
        strengths=["Deterministic benchmark facts are intact."],
        weaknesses=["Packaging can improve."] if should_optimize else [],
        suggested_improvements=["Tighten framing."] if should_optimize else [],
        provider_metadata=ProviderMetadata(provider_name="tracking_stub", provider_mode=ProviderMode.STUB),
    )


def test_baseline_preservation_skips_optimizer_and_marks_trace():
    baseline = build_baseline("enterprise_value_max")
    provider = TrackingStubProvider(
        evaluate_response=make_evaluator_output(should_optimize=False),
        optimize_response=None,
    )
    service = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub")

    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["enterprise_value_max"])

    assert provider.evaluate_calls == 1
    assert provider.optimize_calls == 0
    assert result.final_decision == FinalDecision.BASELINE_ACCEPTED
    assert result.final_recommendation == baseline
    assert result.run_metadata.baseline_preserved is True
    assert "baseline" in result.acceptance_reason.lower()


def test_valid_optimization_is_accepted_and_constraints_remain_unchanged():
    baseline = build_baseline("constrained_fixed_term_and_support")
    candidate = OptimizedRecommendationCandidate(
        recommended_price=baseline.recommendation_choice.recommended_price,
        recommendation_strength=baseline.recommendation_choice.recommendation_strength,
        term_package=baseline.term_recommendation,
        negotiation_levers=baseline.negotiation_levers,
        rationale=list(baseline.rationale) + ["Optimizer improved the decision framing while preserving fixed constraints."],
        caveats=baseline.caveats,
        escalation_required=baseline.escalation_guidance.escalation_required,
        approval_recommended=baseline.escalation_guidance.approval_recommended,
        escalation_reasons=baseline.escalation_guidance.reasons,
        suggested_actions=baseline.escalation_guidance.suggested_actions,
    )
    provider = TrackingStubProvider(
        evaluate_response=make_evaluator_output(should_optimize=True),
        optimize_response=OptimizerOutput(
            summary="Valid constrained refinement.",
            candidate=candidate,
            provider_metadata=ProviderMetadata(provider_name="tracking_stub", provider_mode=ProviderMode.STUB),
        ),
    )
    service = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub")

    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["constrained_fixed_term_and_support"])

    assert result.validation_result is not None
    assert result.validation_result.status == ValidationStatus.PASSED
    assert result.final_decision == FinalDecision.OPTIMIZED_ACCEPTED
    assert "accepted" in result.acceptance_reason.lower()
    assert result.final_recommendation.term_recommendation.recommended_contract_length_months == 12
    assert result.final_recommendation.term_recommendation.recommended_support_tier == SCENARIO_FIXTURES["mid_market_net_new_competitor"].support_tier.value


def test_invalid_optimization_is_rejected_and_falls_back_to_baseline_with_explicit_trace():
    baseline = build_baseline("smb_balanced")
    provider = TrackingStubProvider(
        evaluate_response=make_evaluator_output(should_optimize=True),
        optimize_response=OptimizerOutput(
            summary="Out-of-bounds candidate.",
            candidate=OptimizedRecommendationCandidate(
                recommended_price=PricePoint(
                    annualized_value=baseline.recommendation_choice.benchmark_ceiling_price.annualized_value * 1.1,
                    implementation_fee=baseline.recommendation_choice.benchmark_ceiling_price.implementation_fee,
                    total_contract_value=baseline.recommendation_choice.benchmark_ceiling_price.total_contract_value * 1.1,
                ),
                recommendation_strength="firm",
                term_package=baseline.term_recommendation,
                negotiation_levers=baseline.negotiation_levers,
                rationale=baseline.rationale,
                caveats=baseline.caveats,
                escalation_required=baseline.escalation_guidance.escalation_required,
                approval_recommended=baseline.escalation_guidance.approval_recommended,
            ),
            provider_metadata=ProviderMetadata(provider_name="tracking_stub", provider_mode=ProviderMode.STUB),
        ),
    )
    service = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub")

    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"])

    assert result.final_decision == FinalDecision.OPTIMIZED_REJECTED_BASELINE_KEPT
    assert result.final_recommendation == baseline
    assert any(issue.code == "outside_benchmark_bounds" for issue in result.validation_result.issues)
    assert "violated deterministic validation checks" in result.acceptance_reason.lower()


def test_malformed_provider_response_preserves_baseline_without_crashing():
    provider = TrackingStubProvider(
        evaluate_response=make_evaluator_output(should_optimize=True),
        optimize_response={"missing": "required_fields"},
    )
    service = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub")

    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"])

    assert result.final_decision == FinalDecision.PROVIDER_FAILURE_BASELINE_KEPT
    assert result.final_recommendation == result.baseline_recommendation
    assert result.optimizer_output is None
    assert "malformed" in result.acceptance_reason.lower()


def test_constraint_respect_rejects_violations_and_final_output_honors_constraints():
    baseline = build_baseline("constrained_fixed_term_and_support")
    provider = TrackingStubProvider(
        evaluate_response=make_evaluator_output(should_optimize=True),
        optimize_response=OptimizerOutput(
            summary="Constraint-breaking candidate.",
            candidate=OptimizedRecommendationCandidate(
                recommended_price=baseline.recommendation_choice.recommended_price,
                recommendation_strength=baseline.recommendation_choice.recommendation_strength,
                term_package=replace(
                    baseline.term_recommendation,
                    recommended_contract_length_months=24,
                    recommended_support_tier="enterprise",
                    implementation_fee_guidance=(baseline.term_recommendation.implementation_fee_guidance or 0.0) + 2500.0,
                ),
                negotiation_levers=baseline.negotiation_levers,
                rationale=baseline.rationale,
                caveats=baseline.caveats,
                escalation_required=baseline.escalation_guidance.escalation_required,
                approval_recommended=baseline.escalation_guidance.approval_recommended,
            ),
            provider_metadata=ProviderMetadata(provider_name="tracking_stub", provider_mode=ProviderMode.STUB),
        ),
    )
    service = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub")

    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["constrained_fixed_term_and_support"])

    issue_codes = {issue.code for issue in result.validation_result.issues}
    assert {"fixed_term_violation", "fixed_support_violation", "implementation_scope_violation"} <= issue_codes
    assert result.final_recommendation.term_recommendation.recommended_contract_length_months == 12
    assert result.final_recommendation.term_recommendation.recommended_support_tier == SCENARIO_FIXTURES["mid_market_net_new_competitor"].support_tier.value


def test_escalation_protection_preserves_required_caution_in_final_output():
    mid_market_request = CommercialRecommendationRequest(deal_request=SCENARIO_FIXTURES["mid_market_net_new_competitor"])
    baseline = CommercialRecommendationService().generate_decision_ready_recommendation(mid_market_request)
    escalated_baseline = replace(
        baseline,
        escalation_guidance=EscalationGuidance(
            escalation_required=True,
            approval_recommended=True,
            reasons=["Baseline requires escalation due to weak evidence."],
            suggested_actions=["Escalate before using the recommendation."],
        ),
    )
    provider = TrackingStubProvider(
        evaluate_response=make_evaluator_output(should_optimize=True),
        optimize_response=OptimizerOutput(
            summary="Cleaner-looking but escalation-softened candidate.",
            candidate=OptimizedRecommendationCandidate(
                recommended_price=escalated_baseline.recommendation_choice.recommended_price,
                recommendation_strength=escalated_baseline.recommendation_choice.recommendation_strength,
                term_package=escalated_baseline.term_recommendation,
                negotiation_levers=escalated_baseline.negotiation_levers,
                rationale=escalated_baseline.rationale,
                caveats=escalated_baseline.caveats,
                escalation_required=False,
                approval_recommended=False,
            ),
            provider_metadata=ProviderMetadata(provider_name="tracking_stub", provider_mode=ProviderMode.STUB),
        ),
    )
    service = RecommendationEvaluatorOptimizerService(
        commercial_service=StubCommercialService(escalated_baseline),
        provider=provider,
        execution_mode="offline_stub",
    )

    result = service.run_evaluator_optimizer_loop(mid_market_request)

    assert result.final_decision == FinalDecision.OPTIMIZED_REJECTED_BASELINE_KEPT
    assert result.final_recommendation.escalation_guidance.escalation_required is True
    assert result.final_recommendation.escalation_guidance.approval_recommended is True
    assert any(issue.code == "escalation_softened" for issue in result.validation_result.issues)


def test_determinism_under_stubs_returns_identical_results():
    baseline = build_baseline("smb_balanced")
    candidate = OptimizedRecommendationCandidate(
        recommended_price=baseline.recommendation_choice.recommended_price,
        recommendation_strength=baseline.recommendation_choice.recommendation_strength,
        term_package=baseline.term_recommendation,
        negotiation_levers=baseline.negotiation_levers,
        rationale=list(baseline.rationale) + ["Deterministic stub refinement."],
        caveats=baseline.caveats,
        escalation_required=baseline.escalation_guidance.escalation_required,
        approval_recommended=baseline.escalation_guidance.approval_recommended,
    )

    def run_once():
        provider = TrackingStubProvider(
            evaluate_response=make_evaluator_output(should_optimize=True),
            optimize_response=OptimizerOutput(
                summary="Deterministic candidate.",
                candidate=candidate,
                provider_metadata=ProviderMetadata(provider_name="tracking_stub", provider_mode=ProviderMode.STUB),
            ),
        )
        service = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub")
        return to_serializable(service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"]))

    first = run_once()
    second = run_once()

    assert first == second


def test_serialization_contract_contains_full_traceable_sections():
    baseline = build_baseline("smb_balanced")
    candidate = OptimizedRecommendationCandidate(
        recommended_price=baseline.recommendation_choice.recommended_price,
        recommendation_strength=baseline.recommendation_choice.recommendation_strength,
        term_package=baseline.term_recommendation,
        negotiation_levers=baseline.negotiation_levers,
        rationale=list(baseline.rationale) + ["Serialized output remains tool-ready."],
        caveats=baseline.caveats,
        escalation_required=baseline.escalation_guidance.escalation_required,
        approval_recommended=baseline.escalation_guidance.approval_recommended,
    )
    provider = TrackingStubProvider(
        evaluate_response=make_evaluator_output(should_optimize=True),
        optimize_response=OptimizerOutput(
            summary="Serializable candidate.",
            candidate=candidate,
            provider_metadata=ProviderMetadata(provider_name="tracking_stub", provider_mode=ProviderMode.STUB),
        ),
    )
    service = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub")

    payload = to_serializable(service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"]))

    assert "baseline_recommendation" in payload
    assert "evaluator_output" in payload
    assert "optimizer_output" in payload
    assert "validation_result" in payload
    assert "final_recommendation" in payload
    assert "acceptance_reason" in payload
    assert "evaluator_provider_metadata" in payload
    assert "run_metadata" in payload


def test_no_secrets_offline_mode_still_runs_under_fake_stub_provider_paths(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_BASE_URL", raising=False)
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    monkeypatch.delenv("LLM_TIMEOUT_SECONDS", raising=False)
    monkeypatch.delenv("LLM_MAX_RETRIES", raising=False)

    config = load_llm_provider_config(env_path=Path(__file__).resolve().parents[1] / ".tmp" / "missing_module7.env")
    service = RecommendationEvaluatorOptimizerService(execution_mode="offline_fake")
    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["enterprise_value_max"])

    assert config.openrouter_api_key is None
    assert result.run_metadata.used_live_provider is False
    assert result.evaluator_provider_metadata.provider_mode == ProviderMode.FAKE


def test_optimizer_no_op_boundary_keeps_baseline_and_records_no_effective_change():
    baseline = build_baseline("smb_balanced")
    provider = TrackingStubProvider(
        evaluate_response=make_evaluator_output(should_optimize=True),
        optimize_response=OptimizerOutput(
            summary="No-op candidate.",
            candidate=OptimizedRecommendationCandidate(
                recommended_price=baseline.recommendation_choice.recommended_price,
                recommendation_strength=baseline.recommendation_choice.recommendation_strength,
                term_package=baseline.term_recommendation,
                negotiation_levers=baseline.negotiation_levers,
                rationale=baseline.rationale,
                caveats=baseline.caveats,
                escalation_required=baseline.escalation_guidance.escalation_required,
                approval_recommended=baseline.escalation_guidance.approval_recommended,
            ),
            provider_metadata=ProviderMetadata(provider_name="tracking_stub", provider_mode=ProviderMode.STUB),
        ),
    )
    service = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="offline_stub")

    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"])

    assert result.final_decision == FinalDecision.OPTIMIZED_REJECTED_BASELINE_KEPT
    assert result.final_recommendation == baseline
    assert any(issue.code == "no_effective_change" for issue in result.validation_result.issues)
    assert "did not materially improve" in result.acceptance_reason.lower()
