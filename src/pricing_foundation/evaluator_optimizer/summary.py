from __future__ import annotations

from pricing_foundation.commercial_recommendation.contracts import CommercialRecommendationPackage

from .contracts import EvaluatorOptimizerResult, FinalDecision


def _format_money(value: float | None) -> str:
    return "n/a" if value is None else f"${value:,.2f}"


def _render_price_block(package: CommercialRecommendationPackage) -> list[str]:
    choice = package.recommendation_choice
    floor = choice.benchmark_floor_price
    target = choice.benchmark_target_price
    ceiling = choice.benchmark_ceiling_price
    recommended = choice.recommended_price
    return [
        f"Floor / Target / Ceiling: {_format_money(floor.total_contract_value if floor else None)} / {_format_money(target.total_contract_value if target else None)} / {_format_money(ceiling.total_contract_value if ceiling else None)}",
        f"Recommended package: {_format_money(recommended.total_contract_value if recommended else None)}",
        f"Recommended annualized value: {_format_money(recommended.annualized_value if recommended else None)}",
        f"Implementation fee: {_format_money(recommended.implementation_fee if recommended else None)}",
    ]


def _render_term_block(package: CommercialRecommendationPackage) -> list[str]:
    term = package.term_recommendation
    return [
        f"Contract term: {term.recommended_contract_length_months if term.recommended_contract_length_months is not None else 'n/a'} months",
        f"Support tier: {term.recommended_support_tier or 'n/a'}",
        f"Implementation fee guidance: {_format_money(term.implementation_fee_guidance)}",
        f"Price hold: {term.recommended_price_hold_months if term.recommended_price_hold_months is not None else 'n/a'} months",
        f"Overage policy: {term.recommended_overage_policy or 'n/a'}",
        f"Volume commitment: {term.recommended_volume_commitment or 'n/a'}",
        f"Renewal uplift benchmark: {term.recommended_renewal_uplift_pct if term.recommended_renewal_uplift_pct is not None else 'n/a'}",
    ]


def _render_status_block(package: CommercialRecommendationPackage) -> list[str]:
    escalation = package.escalation_guidance
    return [
        f"Reliability: {package.reliability.tier.value} ({package.reliability.score:.2f})",
        f"Escalation required: {str(escalation.escalation_required).lower()}",
        f"Approval recommended: {str(escalation.approval_recommended).lower()}",
        f"Guardrail findings: {len(package.guardrail_findings)}",
    ]


def render_before_after_summary(result: EvaluatorOptimizerResult) -> str:
    baseline = result.baseline_recommendation
    final = result.final_recommendation
    evaluator = result.evaluator_output
    decision = result.final_decision

    change_lines = [
        f"Final decision: {decision.value}",
        f"Acceptance reason: {result.acceptance_reason}",
    ]
    if evaluator is not None:
        change_lines.append(f"Evaluator disposition: {evaluator.disposition.value}")
        change_lines.append(f"Evaluator summary: {evaluator.overall_summary}")
        if evaluator.suggested_improvements:
            change_lines.append(f"Suggested improvements: {'; '.join(evaluator.suggested_improvements)}")

    if decision == FinalDecision.OPTIMIZED_ACCEPTED:
        change_lines.append("Optimized recommendation was accepted after deterministic validation.")
    elif decision == FinalDecision.OPTIMIZED_REJECTED_BASELINE_KEPT:
        change_lines.append("Optimized recommendation was rejected and the deterministic baseline was retained.")
    elif decision == FinalDecision.PROVIDER_FAILURE_BASELINE_KEPT:
        change_lines.append("Provider execution failed or returned malformed output, so the baseline was retained.")
    else:
        change_lines.append("Baseline recommendation was retained without optimization.")

    lines = [
        "Baseline Recommendation",
        *[f"- {line}" for line in _render_price_block(baseline)],
        *[f"- {line}" for line in _render_term_block(baseline)],
        *[f"- {line}" for line in _render_status_block(baseline)],
        "",
        "Final Recommendation",
        *[f"- {line}" for line in _render_price_block(final)],
        *[f"- {line}" for line in _render_term_block(final)],
        *[f"- {line}" for line in _render_status_block(final)],
        "",
        "Change Summary",
        *[f"- {line}" for line in change_lines],
    ]
    return "\n".join(lines)
