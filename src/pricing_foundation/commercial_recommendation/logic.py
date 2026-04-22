from __future__ import annotations

from dataclasses import replace

from pricing_foundation.pricing_engine.contracts import (
    ContractTermBenchmarksResult,
    DistributionItem,
    PricePoint,
    PricingRecommendationRequest,
    PricingRecommendationResult,
    RecommendationStatus,
    ReliabilityTier,
)

from .contracts import (
    AppliedPostureResult,
    CommercialPolicyConfig,
    GuardrailFinding,
    NegotiationLever,
    PricingPosture,
    RecommendationChoice,
    RecommendationConstraints,
    ScenarioComparisonResult,
    TermPackageRecommendation,
)


def interpolate_value(lower: float, upper: float, weight: float) -> float:
    return lower + ((upper - lower) * weight)


def interpolate_price_point(lower: PricePoint, upper: PricePoint, weight: float) -> PricePoint:
    return PricePoint(
        annualized_value=round(interpolate_value(lower.annualized_value, upper.annualized_value, weight), 2),
        implementation_fee=round(interpolate_value(lower.implementation_fee, upper.implementation_fee, weight), 2),
        total_contract_value=round(interpolate_value(lower.total_contract_value, upper.total_contract_value, weight), 2),
    )


def get_reliability_posture_weights(posture: PricingPosture, reliability_tier: ReliabilityTier) -> tuple[float, float]:
    if posture == PricingPosture.CONSERVATIVE_WIN_ORIENTED:
        return (0.35, 0.50) if reliability_tier in {ReliabilityTier.LOW, ReliabilityTier.INSUFFICIENT} else (0.55, 0.55)
    if posture == PricingPosture.VALUE_MAXIMIZING:
        if reliability_tier == ReliabilityTier.HIGH:
            return 0.45, 0.35
        if reliability_tier == ReliabilityTier.MEDIUM:
            return 0.20, 0.15
        return 0.0, 0.0
    if reliability_tier == ReliabilityTier.MEDIUM:
        return 0.85, 0.85
    if reliability_tier in {ReliabilityTier.LOW, ReliabilityTier.INSUFFICIENT}:
        return 0.65, 0.65
    return 1.0, 1.0


def apply_pricing_posture(
    benchmark_result: PricingRecommendationResult,
    pricing_posture: PricingPosture,
) -> AppliedPostureResult:
    price_bands = benchmark_result.price_bands_result
    if price_bands.status != RecommendationStatus.OK or not price_bands.floor or not price_bands.target or not price_bands.ceiling:
        return AppliedPostureResult(
            pricing_posture=pricing_posture,
            requested_price=None,
            reliability_adjusted_price=None,
            posture_shift_direction="none",
            posture_shift_pct_vs_benchmark_target=None,
            explanation="No benchmark-backed price posture could be applied because price bands were unavailable.",
        )

    reliability_tier = benchmark_result.reliability.tier
    annualized_weight, implementation_weight = get_reliability_posture_weights(pricing_posture, reliability_tier)
    floor = price_bands.floor
    target = price_bands.target
    ceiling = price_bands.ceiling

    if pricing_posture == PricingPosture.CONSERVATIVE_WIN_ORIENTED:
        requested = interpolate_price_point(floor, target, 0.55)
        adjusted = interpolate_price_point(floor, target, annualized_weight)
        direction = "down_from_benchmark_target"
        explanation = "Win-oriented posture biases the recommendation toward the lower half of the benchmark band."
    elif pricing_posture == PricingPosture.VALUE_MAXIMIZING:
        requested = PricePoint(
            annualized_value=round(interpolate_value(target.annualized_value, ceiling.annualized_value, 0.45), 2),
            implementation_fee=round(interpolate_value(target.implementation_fee, ceiling.implementation_fee, 0.35), 2),
            total_contract_value=round(
                interpolate_value(target.total_contract_value, ceiling.total_contract_value, 0.45),
                2,
            ),
        )
        adjusted = PricePoint(
            annualized_value=round(interpolate_value(target.annualized_value, ceiling.annualized_value, annualized_weight), 2),
            implementation_fee=round(interpolate_value(target.implementation_fee, ceiling.implementation_fee, implementation_weight), 2),
            total_contract_value=round(
                interpolate_value(target.total_contract_value, ceiling.total_contract_value, annualized_weight),
                2,
            ),
        )
        direction = "up_from_benchmark_target"
        explanation = "Value-maximizing posture moves above the benchmark target but is pulled back when reliability weakens."
    else:
        requested = target
        adjusted = interpolate_price_point(floor, target, annualized_weight)
        direction = "at_benchmark_target" if adjusted.total_contract_value == target.total_contract_value else "slightly_down_from_benchmark_target"
        explanation = "Balanced posture stays benchmark-grounded and only softens if reliability is weaker than ideal."

    shift_pct = round(((adjusted.total_contract_value - target.total_contract_value) / target.total_contract_value) * 100.0, 2)
    return AppliedPostureResult(
        pricing_posture=pricing_posture,
        requested_price=requested,
        reliability_adjusted_price=adjusted,
        posture_shift_direction=direction,
        posture_shift_pct_vs_benchmark_target=shift_pct,
        explanation=explanation,
    )


def top_distribution_value(items: list[DistributionItem]) -> str | None:
    return items[0].value if items else None


def recommend_term_package(
    deal_request: PricingRecommendationRequest,
    benchmark_result: PricingRecommendationResult,
    constraints: RecommendationConstraints,
) -> TermPackageRecommendation:
    term_result = benchmark_result.contract_term_benchmarks_result
    constrained_fields: list[str] = []
    notes = list(term_result.notes)

    if constraints.fixed_term_months is not None:
        recommended_term = constraints.fixed_term_months
        constrained_fields.append("contract_length_months")
        notes.append("Contract length was held fixed by user constraint.")
    else:
        recommended_term = int(top_distribution_value(term_result.common_contract_lengths)) if term_result.common_contract_lengths else deal_request.contract_length_months

    if constraints.fixed_support_tier is not None:
        recommended_support = constraints.fixed_support_tier.value
        constrained_fields.append("support_tier")
        notes.append("Support tier was held fixed by user constraint.")
    else:
        recommended_support = top_distribution_value(term_result.common_support_tiers) or deal_request.support_tier.value

    implementation_fee = None
    if constraints.implementation_scope_fixed and benchmark_result.price_bands_result.target:
        implementation_fee = benchmark_result.price_bands_result.target.implementation_fee
        constrained_fields.append("implementation_scope")
        notes.append("Implementation fee guidance held near benchmark target because implementation scope is fixed.")
    else:
        implementation_fee = term_result.implementation_fee_target
        if implementation_fee is None and benchmark_result.price_bands_result.target:
            implementation_fee = benchmark_result.price_bands_result.target.implementation_fee

    if term_result.status != RecommendationStatus.OK or term_result.comparable_contract_count < 5:
        confidence = "weak"
        notes.append("Term guidance is thin and should be treated as directional.")
    elif term_result.comparable_contract_count < 10 or benchmark_result.reliability.tier == ReliabilityTier.MEDIUM:
        confidence = "directional"
    else:
        confidence = "strong"

    return TermPackageRecommendation(
        recommended_contract_length_months=recommended_term,
        recommended_support_tier=recommended_support,
        implementation_fee_guidance=implementation_fee,
        recommended_price_hold_months=round(term_result.avg_price_hold_months) if term_result.avg_price_hold_months is not None else None,
        recommended_overage_policy=top_distribution_value(term_result.common_overage_policies),
        recommended_volume_commitment=top_distribution_value(term_result.common_volume_commitments),
        recommended_renewal_uplift_pct=term_result.avg_renewal_uplift_pct,
        confidence=confidence,
        notes=notes,
        constrained_fields=constrained_fields,
    )


def identify_negotiation_levers(
    deal_request: PricingRecommendationRequest,
    term_package: TermPackageRecommendation,
    constraints: RecommendationConstraints,
) -> list[NegotiationLever]:
    levers: list[NegotiationLever] = []

    if constraints.fixed_term_months is None and term_package.recommended_contract_length_months and term_package.recommended_contract_length_months > deal_request.contract_length_months:
        levers.append(
            NegotiationLever(
                lever_name="longer_term_commitment",
                lever_type="term",
                expected_price_effect="supports firmer target pricing and higher total contract value",
                benchmark_basis="Comparable contracts most often clustered around a longer term than the current request.",
                rationale="Longer commitment usually provides stronger commercial justification for holding price discipline.",
            )
        )

    levers.append(
        NegotiationLever(
            lever_name="higher_committed_volume",
            lever_type="volume",
            expected_price_effect="supports firmer total price while allowing flexibility on unit economics",
            benchmark_basis="Module 4 benchmark signals include scale-based price-per-user and price-per-transaction inputs.",
            rationale="Higher committed usage can justify holding the package value even if unit pricing is negotiated.",
        )
    )

    if constraints.fixed_support_tier is None:
        levers.append(
            NegotiationLever(
                lever_name="support_tier_adjustment",
                lever_type="support",
                expected_price_effect="upward when moving to a richer support tier, downward when simplifying support",
                benchmark_basis="Comparable contracts expose common support-tier patterns and support-linked implementation guidance.",
                rationale="Support scope is a clear commercial lever with a structured benchmark trail.",
            )
        )

    levers.append(
        NegotiationLever(
            lever_name="implementation_scope_adjustment",
            lever_type="implementation",
            expected_price_effect="downward when scope is reduced",
            benchmark_basis="Implementation fees are benchmarked separately from recurring price bands.",
            rationale="Reducing implementation scope is the cleanest lever when the customer needs a lower entry point.",
            blocked_by_constraint=constraints.implementation_scope_fixed,
        )
    )

    if not constraints.must_keep_bundle_shape and deal_request.product_bundle.value == "single_product":
        levers.append(
            NegotiationLever(
                lever_name="bundle_expansion",
                lever_type="bundle",
                expected_price_effect="upward",
                benchmark_basis="Bundled deals can justify a higher total package value when the use case supports broader scope.",
                rationale="Bundle expansion can defend price while improving perceived value.",
            )
        )

    levers.append(
        NegotiationLever(
            lever_name="payment_terms_adjustment",
            lever_type="payment_terms",
            expected_price_effect="shorter payment terms support firmer pricing; extended terms may justify some concession",
            benchmark_basis="Contract term benchmarks expose payment-term and policy structure for relevant analogs.",
            rationale="Commercial flexibility on payment mechanics can be traded against price firmness.",
        )
    )
    return levers


def apply_guardrails_and_policy_checks(
    benchmark_result: PricingRecommendationResult,
    posture_result: AppliedPostureResult,
    term_package: TermPackageRecommendation,
    policy_config: CommercialPolicyConfig,
    constraints: RecommendationConstraints,
) -> tuple[RecommendationChoice, list[GuardrailFinding]]:
    findings: list[GuardrailFinding] = []
    floor = benchmark_result.price_bands_result.floor
    target = benchmark_result.price_bands_result.target
    ceiling = benchmark_result.price_bands_result.ceiling
    recommended = posture_result.reliability_adjusted_price

    if not floor or not target or not ceiling or not recommended:
        return (
            RecommendationChoice(
                recommended_price=None,
                benchmark_floor_price=floor,
                benchmark_target_price=target,
                benchmark_ceiling_price=ceiling,
                bounded_within_benchmark=False,
                recommendation_strength="insufficient",
            ),
            findings,
        )

    if recommended.total_contract_value < floor.total_contract_value:
        findings.append(
            GuardrailFinding(
                code="clamped_to_floor",
                severity="warning",
                message="Recommended price was clamped to the benchmark floor.",
                affected_field="recommended_total_contract_value",
            )
        )
        recommended = floor
    if recommended.total_contract_value > ceiling.total_contract_value:
        findings.append(
            GuardrailFinding(
                code="clamped_to_ceiling",
                severity="warning",
                message="Recommended price was clamped to the benchmark ceiling.",
                affected_field="recommended_total_contract_value",
            )
        )
        recommended = ceiling

    if constraints.max_total_contract_value is not None and recommended.total_contract_value > constraints.max_total_contract_value:
        if constraints.max_total_contract_value < floor.total_contract_value:
            findings.append(
                GuardrailFinding(
                    code="constraint_below_floor",
                    severity="review",
                    message="User max price constraint sits below the benchmark floor and should be reviewed.",
                    affected_field="max_total_contract_value",
                )
            )
        else:
            findings.append(
                GuardrailFinding(
                    code="capped_by_user_constraint",
                    severity="info",
                    message="Recommended price was capped by the user-provided maximum total contract value.",
                    affected_field="max_total_contract_value",
                )
            )
            cap = constraints.max_total_contract_value
            ratio = cap / max(recommended.total_contract_value, 1.0)
            recommended = PricePoint(
                annualized_value=round(recommended.annualized_value * ratio, 2),
                implementation_fee=recommended.implementation_fee,
                total_contract_value=round(cap, 2),
            )

    spread_pct = (ceiling.total_contract_value - floor.total_contract_value) / max(target.total_contract_value, 1.0)
    if spread_pct >= policy_config.flag_wide_band_spread_pct:
        findings.append(
            GuardrailFinding(
                code="wide_benchmark_band",
                severity="caution",
                message="Benchmark price band is wide, which reduces practical precision.",
                affected_field="benchmark_band",
            )
        )

    if recommended.implementation_fee / max(recommended.total_contract_value, 1.0) >= policy_config.high_implementation_fee_ratio:
        findings.append(
            GuardrailFinding(
                code="high_implementation_fee_ratio",
                severity="caution",
                message="Implementation fee represents an unusually large share of the total package value.",
                affected_field="implementation_fee",
            )
        )

    if term_package.confidence == "weak":
        findings.append(
            GuardrailFinding(
                code="thin_term_support",
                severity="caution",
                message="Contract-term recommendation is based on thin benchmark support.",
                affected_field="term_package",
            )
        )

    if reliability_tier_rank(benchmark_result.reliability.tier) < reliability_tier_rank(policy_config.minimum_reliability_tier_for_direct_use):
        findings.append(
            GuardrailFinding(
                code="low_reliability_tier",
                severity="caution",
                message="Benchmark reliability tier is below the configured threshold for direct use.",
                affected_field="reliability",
            )
        )
    if benchmark_result.reliability.score < policy_config.minimum_reliability_score_for_direct_use:
        findings.append(
            GuardrailFinding(
                code="low_reliability_score",
                severity="caution",
                message="Benchmark reliability score is below the configured threshold for direct use.",
                affected_field="reliability",
            )
        )

    if benchmark_result.reliability.tier == ReliabilityTier.HIGH:
        strength = "firm"
    elif benchmark_result.reliability.tier == ReliabilityTier.MEDIUM:
        strength = "disciplined"
    elif benchmark_result.reliability.tier == ReliabilityTier.LOW:
        strength = "cautious"
    else:
        strength = "insufficient"

    return (
        RecommendationChoice(
            recommended_price=recommended,
            benchmark_floor_price=floor,
            benchmark_target_price=target,
            benchmark_ceiling_price=ceiling,
            bounded_within_benchmark=floor.total_contract_value <= recommended.total_contract_value <= ceiling.total_contract_value,
            recommendation_strength=strength,
        ),
        findings,
    )


def reliability_tier_rank(tier: ReliabilityTier) -> int:
    return {
        ReliabilityTier.INSUFFICIENT: 0,
        ReliabilityTier.LOW: 1,
        ReliabilityTier.MEDIUM: 2,
        ReliabilityTier.HIGH: 3,
    }[tier]


def build_escalation_guidance(
    benchmark_result: PricingRecommendationResult,
    recommendation_choice: RecommendationChoice,
    guardrail_findings: list[GuardrailFinding],
    policy_config: CommercialPolicyConfig,
) -> tuple[list[str], list[str], bool, bool]:
    reasons: list[str] = []
    suggested_actions: list[str] = []

    if benchmark_result.status != RecommendationStatus.OK:
        reasons.append("Benchmark service did not produce a fully credible recommendation.")
        suggested_actions.append("Review benchmark coverage before using the recommendation directly.")

    if reliability_tier_rank(benchmark_result.reliability.tier) < reliability_tier_rank(policy_config.minimum_reliability_tier_for_direct_use):
        reasons.append("Reliability tier is below the configured threshold for direct use.")
        suggested_actions.append("Escalate to pricing leadership or review benchmark assumptions.")

    if benchmark_result.reliability.score < policy_config.minimum_reliability_score_for_direct_use:
        reasons.append("Reliability score is below the configured threshold for direct use.")
        suggested_actions.append("Seek approval before using the commercial recommendation as-is.")

    review_findings = [finding for finding in guardrail_findings if finding.severity in {"review", "caution"}]
    if review_findings:
        reasons.extend(finding.message for finding in review_findings)
        suggested_actions.append("Review flagged guardrail findings before sending the offer.")

    approval_recommended = False
    if (
        policy_config.approval_threshold_total_contract_value is not None
        and recommendation_choice.recommended_price is not None
        and recommendation_choice.recommended_price.total_contract_value >= policy_config.approval_threshold_total_contract_value
    ):
        approval_recommended = True
        reasons.append("Recommended total contract value exceeds the configured approval threshold.")
        suggested_actions.append("Route through approval because the recommended package exceeds the configured threshold.")

    escalation_required = bool(reasons)
    approval_recommended = approval_recommended or escalation_required
    return reasons, suggested_actions, escalation_required, approval_recommended


def build_rationale(
    benchmark_result: PricingRecommendationResult,
    posture_result: AppliedPostureResult,
    term_package: TermPackageRecommendation,
    recommendation_choice: RecommendationChoice,
    escalation_reasons: list[str],
) -> tuple[list[str], list[str]]:
    rationale = list(benchmark_result.key_influences[:4])
    rationale.append(posture_result.explanation)
    if recommendation_choice.recommended_price is not None:
        rationale.append(
            f"Final recommended total contract value is {recommendation_choice.recommended_price.total_contract_value:,.2f} with a {recommendation_choice.recommendation_strength} recommendation posture."
        )
    if term_package.confidence == "strong":
        rationale.append("Term package recommendation is supported by a solid comparable contract cohort.")
    caveats = list(benchmark_result.insufficiency_reasons)
    caveats.extend(term_package.notes)
    caveats.extend(escalation_reasons)
    return rationale, caveats


def build_scenario_comparison(
    baseline_package,
    variant_package,
    label: str,
    pricing_posture: PricingPosture,
) -> ScenarioComparisonResult:
    baseline_price = baseline_package.recommendation_choice.recommended_price
    variant_price = variant_package.recommendation_choice.recommended_price
    baseline_term = baseline_package.term_recommendation
    variant_term = variant_package.term_recommendation
    tradeoffs: list[str] = []

    price_delta = None
    if baseline_price and variant_price:
        price_delta = round(variant_price.total_contract_value - baseline_price.total_contract_value, 2)
        if price_delta > 0:
            tradeoffs.append("Variant recommends a higher total commercial package.")
        elif price_delta < 0:
            tradeoffs.append("Variant recommends a lower total commercial package.")

    if baseline_term.recommended_contract_length_months != variant_term.recommended_contract_length_months:
        tradeoffs.append(
            f"Contract length shifts from {baseline_term.recommended_contract_length_months} to {variant_term.recommended_contract_length_months} months."
        )
    if baseline_term.recommended_support_tier != variant_term.recommended_support_tier:
        tradeoffs.append(
            f"Support tier shifts from {baseline_term.recommended_support_tier} to {variant_term.recommended_support_tier}."
        )
    reliability_delta = round(variant_package.reliability.score - baseline_package.reliability.score, 2)
    if reliability_delta > 0:
        tradeoffs.append("Variant has stronger benchmark support.")
    elif reliability_delta < 0:
        tradeoffs.append("Variant has weaker benchmark support.")

    return ScenarioComparisonResult(
        label=label,
        status=variant_package.status,
        pricing_posture=pricing_posture,
        recommended_total_contract_value=variant_price.total_contract_value if variant_price else None,
        benchmark_target_total_contract_value=variant_package.benchmark_facts.price_bands_result.target.total_contract_value
        if variant_package.benchmark_facts.price_bands_result.target
        else None,
        reliability_score=variant_package.reliability.score,
        reliability_tier=variant_package.reliability.tier,
        recommended_contract_length_months=variant_term.recommended_contract_length_months,
        recommended_support_tier=variant_term.recommended_support_tier,
        price_delta_vs_baseline=price_delta,
        reliability_delta_vs_baseline=reliability_delta,
        notable_tradeoffs=tradeoffs,
    )


def clone_request_with_updates(request: PricingRecommendationRequest, **updates) -> PricingRecommendationRequest:
    return replace(request, **updates)
