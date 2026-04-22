from __future__ import annotations

import json

import pytest

from pricing_foundation import COMMERCIAL_SCENARIOS
from pricing_foundation.evaluator_optimizer import (
    LLMProviderConfig,
    OpenRouterLiveReadyProvider,
    RecommendationEvaluatorOptimizerService,
    RecommendationProviderSetupError,
    render_before_after_summary,
)
from pricing_foundation.evaluator_optimizer.contracts import FinalDecision


def build_config(api_key: str | None = "test-key") -> LLMProviderConfig:
    return LLMProviderConfig(
        openrouter_api_key=api_key,
        openrouter_base_url="https://openrouter.ai/api/v1",
        openrouter_model="z-ai/glm-5.1",
        llm_timeout_seconds=30.0,
        llm_max_retries=2,
    )


def test_live_provider_requires_api_key_for_execution():
    provider = OpenRouterLiveReadyProvider(config=build_config(api_key=None))
    baseline = RecommendationEvaluatorOptimizerService().get_baseline_recommendation(COMMERCIAL_SCENARIOS["smb_balanced"])

    with pytest.raises(RecommendationProviderSetupError):
        provider.evaluate(
            evaluator_input=type("EvaluatorInputProxy", (), {"baseline_recommendation": baseline, "execution_mode": "live"})()
        )


def test_live_provider_parses_evaluator_output_from_stubbed_transport():
    def transport(url, payload, headers, timeout_seconds):
        assert url.endswith("/chat/completions")
        assert payload["model"] == "z-ai/glm-5.1"
        assert payload["response_format"]["type"] == "json_schema"
        assert payload["response_format"]["json_schema"]["strict"] is True
        assert "Authorization" in headers
        return {
            "id": "resp-eval",
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            {
                                "disposition": "optimize",
                                "should_optimize": True,
                                "overall_summary": "Baseline is good but should be refined.",
                                "findings": [
                                    {
                                        "category": "explanation_quality",
                                        "score": 71,
                                        "assessment": "mixed",
                                        "summary": "Rationale is valid but can be clearer.",
                                    }
                                ],
                                "strengths": ["Benchmark evidence is traceable."],
                                "weaknesses": ["Explanation can improve."],
                                "suggested_improvements": ["Clarify the recommended package."],
                            }
                        ),
                        "reasoning_details": [{"type": "reasoning.summary", "summary": "hidden"}],
                    },
                }
            ],
        }

    baseline = RecommendationEvaluatorOptimizerService().get_baseline_recommendation(COMMERCIAL_SCENARIOS["smb_balanced"])
    provider = OpenRouterLiveReadyProvider(config=build_config(), transport=transport)

    result = provider.evaluate(
        evaluator_input=type("EvaluatorInputProxy", (), {"baseline_recommendation": baseline, "execution_mode": "live_openrouter"})()
    )

    assert result.should_optimize is True
    assert result.provider_metadata.model_name == "z-ai/glm-5.1"
    assert "reasoning_details_present" in result.provider_metadata.raw_status


def test_live_provider_parses_optimizer_output_and_service_validates_it():
    baseline = RecommendationEvaluatorOptimizerService().get_baseline_recommendation(COMMERCIAL_SCENARIOS["smb_balanced"])

    responses = iter(
        [
            {
                "id": "resp-eval",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "disposition": "optimize",
                                    "should_optimize": True,
                                    "overall_summary": "Optimize the framing.",
                                    "findings": [],
                                    "strengths": ["Structured baseline exists."],
                                    "weaknesses": ["Summary can improve."],
                                    "suggested_improvements": ["Tighten rationale."],
                                }
                            ),
                        },
                    }
                ],
            },
            {
                "id": "resp-opt",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "summary": "Refined rationale while preserving deterministic pricing.",
                                    "candidate": {
                                        "recommended_price": {
                                            "annualized_value": baseline.recommendation_choice.recommended_price.annualized_value,
                                            "implementation_fee": baseline.recommendation_choice.recommended_price.implementation_fee,
                                            "total_contract_value": baseline.recommendation_choice.recommended_price.total_contract_value,
                                        },
                                        "recommendation_strength": baseline.recommendation_choice.recommendation_strength,
                                        "term_package": {
                                            "recommended_contract_length_months": baseline.term_recommendation.recommended_contract_length_months,
                                            "recommended_support_tier": baseline.term_recommendation.recommended_support_tier,
                                            "implementation_fee_guidance": baseline.term_recommendation.implementation_fee_guidance,
                                            "recommended_price_hold_months": baseline.term_recommendation.recommended_price_hold_months,
                                            "recommended_overage_policy": baseline.term_recommendation.recommended_overage_policy,
                                            "recommended_volume_commitment": baseline.term_recommendation.recommended_volume_commitment,
                                            "recommended_renewal_uplift_pct": baseline.term_recommendation.recommended_renewal_uplift_pct,
                                            "confidence": baseline.term_recommendation.confidence,
                                            "notes": baseline.term_recommendation.notes,
                                            "constrained_fields": baseline.term_recommendation.constrained_fields,
                                        },
                                        "negotiation_levers": [
                                            {
                                                "lever_name": lever.lever_name,
                                                "lever_type": lever.lever_type,
                                                "expected_price_effect": lever.expected_price_effect,
                                                "benchmark_basis": lever.benchmark_basis,
                                                "rationale": lever.rationale,
                                                "blocked_by_constraint": lever.blocked_by_constraint,
                                            }
                                            for lever in baseline.negotiation_levers
                                        ],
                                        "rationale": list(baseline.rationale) + ["Live provider parser test added a clearer explanation."],
                                        "caveats": baseline.caveats,
                                        "escalation_required": baseline.escalation_guidance.escalation_required,
                                        "approval_recommended": baseline.escalation_guidance.approval_recommended,
                                        "escalation_reasons": baseline.escalation_guidance.reasons,
                                        "suggested_actions": baseline.escalation_guidance.suggested_actions,
                                    },
                                }
                            ),
                        },
                    }
                ],
            },
        ]
    )

    provider = OpenRouterLiveReadyProvider(config=build_config(), transport=lambda *args, **kwargs: next(responses))
    service = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="live_openrouter")

    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"])

    assert result.final_decision == FinalDecision.OPTIMIZED_ACCEPTED
    assert result.validation_result is not None
    assert result.validation_result.accepted is True
    assert "Live provider parser test added a clearer explanation." in result.final_recommendation.rationale[-1]


def test_live_provider_malformed_response_falls_back_cleanly():
    provider = OpenRouterLiveReadyProvider(
        config=build_config(),
        transport=lambda *args, **kwargs: {"choices": [{"message": {"content": "{not valid json}"}}]},
    )
    service = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="live_openrouter")

    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"])

    assert result.final_decision == FinalDecision.PROVIDER_FAILURE_BASELINE_KEPT
    assert result.final_recommendation == result.baseline_recommendation
    assert "valid json" in result.acceptance_reason.lower() or "malformed" in result.acceptance_reason.lower()


def test_before_after_summary_renders_for_live_style_result():
    provider = OpenRouterLiveReadyProvider(
        config=build_config(),
        transport=lambda *args, **kwargs: {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps(
                            {
                                "disposition": "approve_baseline",
                                "should_optimize": False,
                                "overall_summary": "Baseline is already sufficient.",
                                "findings": [],
                                "strengths": ["Baseline is traceable."],
                                "weaknesses": [],
                                "suggested_improvements": [],
                            }
                        )
                    },
                }
            ]
        },
    )
    service = RecommendationEvaluatorOptimizerService(provider=provider, execution_mode="live_openrouter")

    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["enterprise_value_max"])
    summary = render_before_after_summary(result)

    assert "Baseline Recommendation" in summary
    assert "Final Recommendation" in summary
    assert "Change Summary" in summary
