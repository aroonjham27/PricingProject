from __future__ import annotations

from pricing_foundation.commercial_recommendation.contracts import CommercialRecommendationPackage

from .contracts import (
    OptimizedRecommendationCandidate,
    OptimizedOutputValidationResult,
    ValidationIssue,
    ValidationStatus,
)


def validate_optimized_output(
    baseline_recommendation: CommercialRecommendationPackage,
    candidate: OptimizedRecommendationCandidate | None,
) -> OptimizedOutputValidationResult:
    issues: list[ValidationIssue] = []

    if candidate is None:
        return OptimizedOutputValidationResult(
            status=ValidationStatus.REJECTED,
            accepted=False,
            issues=[
                ValidationIssue(
                    field_path="candidate",
                    code="missing_candidate",
                    message="Optimizer did not return a structured candidate recommendation.",
                )
            ],
            normalized_candidate=None,
            summary="Optimization candidate was missing.",
        )

    baseline_request = baseline_recommendation.request
    baseline_choice = baseline_recommendation.recommendation_choice
    baseline_term = baseline_recommendation.term_recommendation
    baseline_escalation = baseline_recommendation.escalation_guidance
    constraints = baseline_request.constraints

    if candidate.recommended_price is None:
        issues.append(
            ValidationIssue(
                field_path="recommended_price",
                code="missing_price",
                message="Optimized candidate must include a structured recommended price.",
            )
        )
    elif baseline_choice.benchmark_floor_price and baseline_choice.benchmark_ceiling_price:
        floor = baseline_choice.benchmark_floor_price.total_contract_value
        ceiling = baseline_choice.benchmark_ceiling_price.total_contract_value
        total_contract_value = candidate.recommended_price.total_contract_value
        if total_contract_value < floor or total_contract_value > ceiling:
            issues.append(
                ValidationIssue(
                    field_path="recommended_price.total_contract_value",
                    code="outside_benchmark_bounds",
                    message="Optimized candidate price falls outside deterministic benchmark bounds.",
                )
            )

    if constraints.max_total_contract_value is not None and candidate.recommended_price is not None:
        if candidate.recommended_price.total_contract_value > constraints.max_total_contract_value:
            issues.append(
                ValidationIssue(
                    field_path="recommended_price.total_contract_value",
                    code="exceeds_user_cap",
                    message="Optimized candidate exceeds the user-provided maximum total contract value.",
                )
            )

    if candidate.term_package is None:
        issues.append(
            ValidationIssue(
                field_path="term_package",
                code="missing_term_package",
                message="Optimized candidate must include a structured term package.",
            )
        )
    else:
        if constraints.fixed_term_months is not None and candidate.term_package.recommended_contract_length_months != constraints.fixed_term_months:
            issues.append(
                ValidationIssue(
                    field_path="term_package.recommended_contract_length_months",
                    code="fixed_term_violation",
                    message="Optimized candidate violates the fixed contract length constraint.",
                )
            )
        if constraints.fixed_support_tier is not None and candidate.term_package.recommended_support_tier != constraints.fixed_support_tier.value:
            issues.append(
                ValidationIssue(
                    field_path="term_package.recommended_support_tier",
                    code="fixed_support_violation",
                    message="Optimized candidate violates the fixed support tier constraint.",
                )
            )
        if constraints.implementation_scope_fixed and candidate.term_package.implementation_fee_guidance != baseline_term.implementation_fee_guidance:
            issues.append(
                ValidationIssue(
                    field_path="term_package.implementation_fee_guidance",
                    code="implementation_scope_violation",
                    message="Optimized candidate changes implementation fee guidance despite fixed implementation scope.",
                )
            )

    if constraints.must_keep_bundle_shape and candidate.negotiation_levers:
        if any(lever.lever_name == "bundle_expansion" for lever in candidate.negotiation_levers):
            issues.append(
                ValidationIssue(
                    field_path="negotiation_levers",
                    code="bundle_shape_violation",
                    message="Optimized candidate recommends bundle expansion despite a fixed bundle-shape constraint.",
                )
            )

    if baseline_escalation.escalation_required and candidate.escalation_required is False:
        issues.append(
            ValidationIssue(
                field_path="escalation_required",
                code="escalation_softened",
                message="Optimized candidate weakens escalation even though baseline escalation is required.",
            )
        )
    if baseline_escalation.approval_recommended and candidate.approval_recommended is False:
        issues.append(
            ValidationIssue(
                field_path="approval_recommended",
                code="approval_softened",
                message="Optimized candidate weakens approval guidance even though baseline approval is recommended.",
            )
        )

    if candidate.rationale is not None and any(not item.strip() for item in candidate.rationale):
        issues.append(
            ValidationIssue(
                field_path="rationale",
                code="empty_rationale_entry",
                message="Optimized candidate rationale contains an empty entry.",
            )
        )
    if candidate.caveats is not None and any(not item.strip() for item in candidate.caveats):
        issues.append(
            ValidationIssue(
                field_path="caveats",
                code="empty_caveat_entry",
                message="Optimized candidate caveats contain an empty entry.",
            )
        )

    changed_anything = any(
        [
            candidate.recommended_price is not None and candidate.recommended_price != baseline_choice.recommended_price,
            candidate.recommendation_strength is not None and candidate.recommendation_strength != baseline_choice.recommendation_strength,
            candidate.term_package is not None and candidate.term_package != baseline_term,
            candidate.negotiation_levers is not None and candidate.negotiation_levers != baseline_recommendation.negotiation_levers,
            candidate.rationale is not None and candidate.rationale != baseline_recommendation.rationale,
            candidate.caveats is not None and candidate.caveats != baseline_recommendation.caveats,
            candidate.escalation_required is not None and candidate.escalation_required != baseline_escalation.escalation_required,
            candidate.approval_recommended is not None and candidate.approval_recommended != baseline_escalation.approval_recommended,
            bool(candidate.escalation_reasons),
            bool(candidate.suggested_actions),
        ]
    )
    if not changed_anything:
        issues.append(
            ValidationIssue(
                field_path="candidate",
                code="no_effective_change",
                message="Optimized candidate does not change the baseline recommendation in any material way.",
                severity="warning",
            )
        )

    hard_errors = [issue for issue in issues if issue.severity == "error"]
    accepted = not hard_errors
    status = ValidationStatus.PASSED if accepted else ValidationStatus.REJECTED
    summary = "Optimized candidate satisfied deterministic validation checks." if accepted else "Optimized candidate violated deterministic validation checks."

    return OptimizedOutputValidationResult(
        status=status,
        accepted=accepted,
        issues=issues,
        normalized_candidate=candidate if accepted else None,
        summary=summary,
    )
