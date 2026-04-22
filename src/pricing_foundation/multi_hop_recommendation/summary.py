from __future__ import annotations

from pricing_foundation.evaluator_optimizer.summary import _format_money

from .contracts import MultiHopRecommendationResult


def render_multi_hop_summary(result: MultiHopRecommendationResult) -> str:
    baseline = result.baseline_recommendation
    final = result.final_recommendation
    lines = [
        "Baseline Recommendation",
        f"- Reliability: {baseline.reliability.tier.value} ({baseline.reliability.score:.2f})",
        f"- Recommended package: {_format_money(baseline.recommendation_choice.recommended_price.total_contract_value if baseline.recommendation_choice.recommended_price else None)}",
        f"- Escalation required: {str(baseline.escalation_guidance.escalation_required).lower()}",
        "",
        "Multi-Hop Status",
        f"- Eligibility decision: {result.eligibility_assessment.decision.value}",
        f"- Final mode: {result.final_recommendation_mode.value}",
        f"- Outcome: {result.outcome.value}",
        f"- Acceptance reason: {result.acceptance_reason}",
        f"- Connected evidence paths considered: {len(result.connected_evidence_paths)}",
        "",
        "Final Recommendation",
        f"- Recommended package: {_format_money(final.recommendation_choice.recommended_price.total_contract_value if final.recommendation_choice.recommended_price else None)}",
        f"- Recommendation strength: {final.recommendation_choice.recommendation_strength}",
        f"- Escalation required: {str(final.escalation_guidance.escalation_required).lower()}",
        f"- Approval recommended: {str(final.escalation_guidance.approval_recommended).lower()}",
    ]
    if result.eligibility_assessment.reasons:
        lines.insert(11, f"- Trigger reasons: {'; '.join(result.eligibility_assessment.reasons)}")
    if result.synthesis_output is not None:
        lines.extend(["", "Synthesis Summary", f"- {result.synthesis_output.summary}"])
    if final.rationale:
        lines.extend(["", "Rationale", *[f"- {item}" for item in final.rationale[:4]]])
    if final.caveats:
        lines.extend(["", "Caveats", *[f"- {item}" for item in final.caveats[:4]]])
    return "\n".join(lines)
