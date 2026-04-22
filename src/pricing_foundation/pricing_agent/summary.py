from __future__ import annotations

from pricing_foundation.evaluator_optimizer.summary import _format_money

from .contracts import PricingAgentResult, PricingAgentRoutingDecision


def _render_package_block(prefix: str, package) -> list[str]:
    if package is None:
        return [f"{prefix}: n/a"]
    choice = package.recommendation_choice
    term = package.term_recommendation
    escalation = package.escalation_guidance
    return [
        f"{prefix} package: {_format_money(choice.recommended_price.total_contract_value if choice.recommended_price else None)}",
        f"{prefix} floor / target / ceiling: {_format_money(choice.benchmark_floor_price.total_contract_value if choice.benchmark_floor_price else None)} / {_format_money(choice.benchmark_target_price.total_contract_value if choice.benchmark_target_price else None)} / {_format_money(choice.benchmark_ceiling_price.total_contract_value if choice.benchmark_ceiling_price else None)}",
        f"{prefix} term: {term.recommended_contract_length_months if term.recommended_contract_length_months is not None else 'n/a'} months",
        f"{prefix} support: {term.recommended_support_tier or 'n/a'}",
        f"{prefix} reliability: {package.reliability.tier.value} ({package.reliability.score:.2f})",
        f"{prefix} escalation required: {str(escalation.escalation_required).lower()}",
    ]


def summarize_pricing_agent_result(result: PricingAgentResult) -> str:
    lines = [
        "Pricing Agent Result",
        f"- Route: {result.routing_decision.decision.value}",
        f"- Final mode: {result.final_recommendation_mode.value}",
        f"- Routing reasons: {'; '.join(result.routing_decision.reasons) if result.routing_decision.reasons else 'n/a'}",
    ]
    if result.missing_information is not None:
        lines.extend(
            [
                f"- Missing fields: {', '.join(result.missing_information.missing_required_fields)}",
                f"- Suggested next fields: {', '.join(result.missing_information.suggested_next_fields)}",
                *[f"- Guidance: {item}" for item in result.missing_information.guidance],
            ]
        )
        return "\n".join(lines)

    lines.extend(
        [
            "",
            "Baseline Recommendation",
            *[f"- {item}" for item in _render_package_block("Baseline", result.baseline_recommendation)],
            "",
            "Final Recommendation",
            *[f"- {item}" for item in _render_package_block("Final", result.final_recommendation)],
        ]
    )
    if result.routing_decision.decision == PricingAgentRoutingDecision.LIVE_OPTIMIZED_RECOMMENDATION and result.evaluator_optimizer_result is not None:
        lines.extend(
            [
                "",
                "Optimization",
                f"- Final decision: {result.evaluator_optimizer_result.final_decision.value}",
                f"- Acceptance reason: {result.evaluator_optimizer_result.acceptance_reason}",
            ]
        )
    if result.routing_decision.decision == PricingAgentRoutingDecision.MULTI_HOP_RECOMMENDATION and result.multi_hop_result is not None:
        lines.extend(
            [
                "",
                "Multi-Hop",
                f"- Eligibility: {result.multi_hop_result.eligibility_assessment.decision.value}",
                f"- Outcome: {result.multi_hop_result.outcome.value}",
                f"- Acceptance reason: {result.multi_hop_result.acceptance_reason}",
            ]
        )
    if result.multi_hop_suggestion is not None and result.multi_hop_suggestion.suggested:
        lines.extend(
            [
                "",
                "Suggestion",
                f"- Multi-hop available: true",
                f"- Suggestion reasons: {'; '.join(result.multi_hop_suggestion.reasons)}",
            ]
        )
    if result.trace_notes:
        lines.extend(["", "Trace", *[f"- {item}" for item in result.trace_notes]])
    return "\n".join(lines)
