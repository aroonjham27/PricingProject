from __future__ import annotations

import math
from collections import Counter
from dataclasses import replace

from pricing_foundation.commercial_recommendation.contracts import CommercialRecommendationPackage, EscalationGuidance
from pricing_foundation.evaluator_optimizer.contracts import ValidationIssue, ValidationStatus
from pricing_foundation.evaluator_optimizer.validation import validate_optimized_output
from pricing_foundation.pricing_engine.contracts import PricePoint, ReliabilityTier
from pricing_foundation.pricing_engine.repository import PricingInputRecord

from .contracts import (
    ComponentBenchmark,
    ConnectedEvidencePath,
    EvidenceGapFinding,
    MultiHopEligibilityAssessment,
    MultiHopEligibilityDecision,
    MultiHopRecommendationRequest,
    MultiHopSynthesizedCandidate,
    MultiHopValidationResult,
    RecommendationMode,
)


def median(values: list[float]) -> float | None:
    filtered = sorted(value for value in values if value is not None)
    if not filtered:
        return None
    midpoint = len(filtered) // 2
    if len(filtered) % 2:
        return float(filtered[midpoint])
    return float((filtered[midpoint - 1] + filtered[midpoint]) / 2)


def mode_value(values: list[str | int | None]) -> str | int | None:
    filtered = [value for value in values if value is not None]
    if not filtered:
        return None
    return Counter(filtered).most_common(1)[0][0]


def assess_multi_hop_eligibility(
    request: MultiHopRecommendationRequest,
    baseline: CommercialRecommendationPackage,
) -> MultiHopEligibilityAssessment:
    reliability = baseline.reliability
    explicit_request = request.creative_pricing_requested or request.multi_hop_override_requested
    reasons: list[str] = []

    if explicit_request:
        reasons.append("User explicitly requested creative or multi-hop pricing analysis.")
        if reliability.score >= 80:
            reasons.append("Direct analog reliability is already high, so this run is exploratory rather than necessary.")
        return MultiHopEligibilityAssessment(
            decision=MultiHopEligibilityDecision.EXPLICIT_RUN,
            reasons=reasons,
            reliability_tier=reliability.tier,
            reliability_score=reliability.score,
            explicit_request=True,
            benchmark_status=baseline.status.value,
        )

    if reliability.tier == ReliabilityTier.LOW and reliability.score < 60:
        reasons.append("Reliability is below the automatic multi-hop trigger threshold (low tier and score under 60).")
        return MultiHopEligibilityAssessment(
            decision=MultiHopEligibilityDecision.AUTO_TRIGGER,
            reasons=reasons,
            reliability_tier=reliability.tier,
            reliability_score=reliability.score,
            explicit_request=False,
            benchmark_status=baseline.status.value,
        )

    if 60 <= reliability.score < 80:
        reasons.append("Reliability is moderate; multi-hop may be useful but should be surfaced only as an option.")
        return MultiHopEligibilityAssessment(
            decision=MultiHopEligibilityDecision.SUGGEST_ONLY,
            reasons=reasons,
            reliability_tier=reliability.tier,
            reliability_score=reliability.score,
            explicit_request=False,
            benchmark_status=baseline.status.value,
        )

    reasons.append("Direct analog evidence is strong enough that multi-hop should remain inactive.")
    return MultiHopEligibilityAssessment(
        decision=MultiHopEligibilityDecision.INACTIVE,
        reasons=reasons,
        reliability_tier=reliability.tier,
        reliability_score=reliability.score,
        explicit_request=False,
        benchmark_status=baseline.status.value,
    )


def analyze_evidence_gaps(baseline: CommercialRecommendationPackage) -> list[EvidenceGapFinding]:
    benchmark = baseline.benchmark_facts
    comparable_result = benchmark.comparable_deals_result
    term_result = benchmark.contract_term_benchmarks_result
    reliability = baseline.reliability
    gaps: list[EvidenceGapFinding] = []

    comparable_count = len(comparable_result.comparable_deals)
    if comparable_count < 10:
        gaps.append(
            EvidenceGapFinding(
                code="sparse_direct_analog_coverage",
                severity="high" if comparable_count < 6 else "medium",
                summary="Direct benchmark-ready comparable coverage is thinner than ideal.",
                observed_value=float(comparable_count),
                threshold=10.0,
            )
        )

    avg_match = (
        sum(item.match_score for item in comparable_result.comparable_deals) / comparable_count
        if comparable_count
        else 0.0
    )
    if avg_match < 85:
        gaps.append(
            EvidenceGapFinding(
                code="weak_match_strength",
                severity="medium",
                summary="The comparable cohort is directionally usable but lacks strong overall match quality.",
                observed_value=round(avg_match, 2),
                threshold=85.0,
            )
        )

    if comparable_result.exact_lifecycle_pool_size < 20:
        gaps.append(
            EvidenceGapFinding(
                code="sparse_lifecycle_cohort",
                severity="medium",
                summary="The exact lifecycle cohort is relatively small, which weakens direct analog confidence.",
                observed_value=float(comparable_result.exact_lifecycle_pool_size),
                threshold=20.0,
            )
        )

    completeness_values = [
        deal.pricing_detail_completeness_pct
        for deal in comparable_result.comparable_deals
        if deal.pricing_detail_completeness_pct is not None
    ]
    avg_completeness = sum(completeness_values) / len(completeness_values) if completeness_values else 0.0
    if avg_completeness < 0.85:
        gaps.append(
            EvidenceGapFinding(
                code="weak_pricing_completeness",
                severity="medium",
                summary="Relevant comparables have weaker pricing-detail completeness than ideal.",
                observed_value=round(avg_completeness, 2),
                threshold=0.85,
            )
        )

    if term_result.comparable_contract_count < 10:
        gaps.append(
            EvidenceGapFinding(
                code="weak_term_support",
                severity="medium",
                summary="Contract-term evidence is thin for the comparable cohort.",
                observed_value=float(term_result.comparable_contract_count),
                threshold=10.0,
            )
        )

    points = benchmark.win_rate_impact_result.position_points
    if len(points) >= 3:
        floor_rate = points[0].associated_win_rate
        target_rate = points[1].associated_win_rate
        if floor_rate is not None and target_rate is not None and target_rate > floor_rate:
            gaps.append(
                EvidenceGapFinding(
                    code="non_monotonic_win_rate_signal",
                    severity="low",
                    summary="Observed win-rate sensitivity is not perfectly monotonic across floor and target price positions.",
                    observed_value=round(target_rate - floor_rate, 4),
                    threshold=0.0,
                )
            )

    if not gaps and reliability.tier == ReliabilityTier.LOW and reliability.score < 60:
        gaps.append(
            EvidenceGapFinding(
                code="low_reliability_trigger",
                severity="medium",
                summary="Overall benchmark reliability is below the automatic multi-hop threshold, so direct evidence should be treated cautiously.",
                observed_value=reliability.score,
                threshold=60.0,
            )
        )
    elif not gaps and 60 <= reliability.score < 80:
        gaps.append(
            EvidenceGapFinding(
                code="moderate_reliability_signal",
                severity="low",
                summary="Benchmark reliability is moderate rather than strong, so multi-hop evidence may still add useful context.",
                observed_value=reliability.score,
                threshold=80.0,
            )
        )

    return gaps


def _log_scale_closeness(request_value: int | None, candidate_value: int | None) -> float:
    if request_value is None or candidate_value is None or request_value <= 0 or candidate_value <= 0:
        return 0.0
    distance = abs(math.log(request_value) - math.log(candidate_value))
    return max(0.0, 1.0 - (distance / math.log(4.0)))


def _component_predicates(request: MultiHopRecommendationRequest):
    deal = request.commercial_request.deal_request
    return {
        "lifecycle": (deal.lifecycle_type.value, lambda record: record.customer_lifecycle_type == deal.lifecycle_type.value),
        "segment": (deal.customer_segment.value, lambda record: record.segment == deal.customer_segment.value),
        "region": (deal.region.value, lambda record: record.sales_region.lower() == deal.region.value.lower()),
        "product_family": (
            deal.product_family or "unknown",
            lambda record: deal.product_family is not None and (record.primary_product_family or "").lower() == deal.product_family.lower(),
        ),
        "bundle": (deal.product_bundle.value, lambda record: record.bundle_flag == deal.bundle_flag),
        "support_tier": (deal.support_tier.value, lambda record: record.support_tier_requested == deal.support_tier.value),
        "implementation_complexity": (
            deal.implementation_complexity.value,
            lambda record: record.implementation_complexity == deal.implementation_complexity.value,
        ),
        "term_proximity": (
            f"{deal.contract_length_months}_months",
            lambda record: record.term_months is not None and abs(record.term_months - deal.contract_length_months) <= 12,
        ),
        "user_scale": (
            str(deal.user_count) if deal.user_count is not None else "missing",
            lambda record: _log_scale_closeness(deal.user_count, record.estimated_users) >= 0.55,
        ),
        "transaction_scale": (
            str(deal.annual_transactions) if deal.annual_transactions is not None else "missing",
            lambda record: _log_scale_closeness(deal.annual_transactions, record.annual_transaction_estimate) >= 0.55,
        ),
    }


def construct_component_benchmarks(
    request: MultiHopRecommendationRequest,
    pricing_records: list[PricingInputRecord],
) -> list[ComponentBenchmark]:
    benchmarks: list[ComponentBenchmark] = []
    for component_name, (component_value, predicate) in _component_predicates(request).items():
        matching = [record for record in pricing_records if predicate(record)]
        if not matching:
            continue

        benchmark_ready = [
            record
            for record in matching
            if record.pricing_benchmark_ready_flag
            and record.outcome == "won"
            and record.total_contract_value is not None
            and record.annualized_contract_value is not None
        ]
        total_cohort_size = len(matching)
        won_count = sum(1 for record in matching if record.win_flag)
        win_rate = round(won_count / total_cohort_size, 4) if total_cohort_size else None
        support_strength = round(min(100.0, (len(benchmark_ready) * 5.0) + (total_cohort_size * 1.25)), 2)
        completeness_values = [
            record.pricing_detail_completeness_pct
            for record in matching
            if record.pricing_detail_completeness_pct is not None
        ]
        notes: list[str] = []
        if len(benchmark_ready) < 6:
            notes.append("Benchmark-ready support is relatively thin for this component.")
        if win_rate is not None and win_rate < 0.35:
            notes.append("This component cohort has a relatively weak historical win rate.")

        benchmarks.append(
            ComponentBenchmark(
                component_name=component_name,
                component_value=str(component_value),
                total_cohort_size=total_cohort_size,
                benchmark_ready_count=len(benchmark_ready),
                won_count=won_count,
                support_strength_score=support_strength,
                win_rate=win_rate,
                median_total_contract_value=median([record.total_contract_value for record in benchmark_ready]),
                median_annualized_value=median([record.annualized_contract_value for record in benchmark_ready]),
                median_discount_pct=median([record.effective_discount_pct for record in benchmark_ready]),
                common_term_months=mode_value([record.term_months for record in matching]),
                common_support_tier=mode_value([record.support_tier_requested for record in matching]),
                avg_pricing_completeness_pct=round(sum(completeness_values) / len(completeness_values), 4)
                if completeness_values
                else None,
                notes=notes,
            )
        )

    benchmarks.sort(key=lambda item: (-item.support_strength_score, -item.benchmark_ready_count, item.component_name))
    return benchmarks


def build_connected_evidence_paths(component_benchmarks: list[ComponentBenchmark]) -> list[ConnectedEvidencePath]:
    index = {item.component_name: item for item in component_benchmarks}
    path_specs = [
        ("core_fit", "Lifecycle + Segment + Region", ["lifecycle", "segment", "region"]),
        ("scale_fit", "Lifecycle + Scale", ["lifecycle", "transaction_scale", "user_scale"]),
        ("product_fit", "Product + Delivery", ["product_family", "bundle", "support_tier", "implementation_complexity"]),
        ("term_fit", "Lifecycle + Term + Support", ["lifecycle", "term_proximity", "support_tier"]),
    ]
    paths: list[ConnectedEvidencePath] = []
    for path_id, label, names in path_specs:
        components = [index[name] for name in names if name in index]
        if len(components) < 2:
            continue
        anchors = [item.median_total_contract_value for item in components if item.median_total_contract_value is not None]
        support_strength = round(sum(item.support_strength_score for item in components) / len(components), 2)

        contradiction_flags: list[str] = []
        if len(anchors) >= 2:
            anchor_median = median(anchors) or 0.0
            spread = (max(anchors) - min(anchors)) / max(anchor_median, 1.0)
            pricing_coherence = round(max(0.0, 100.0 - (spread * 100.0)), 2)
            if spread > 0.65:
                contradiction_flags.append("wide_price_anchor_dispersion")
        else:
            pricing_coherence = 70.0 if anchors else 35.0

        term_values = [item.common_term_months for item in components if item.common_term_months is not None]
        support_values = [item.common_support_tier for item in components if item.common_support_tier is not None]
        term_coherence = 75.0
        if len(set(term_values)) > 1:
            term_coherence -= 20.0
            contradiction_flags.append("term_misalignment")
        if len(set(support_values)) > 1:
            term_coherence -= 10.0

        win_rates = [item.win_rate for item in components if item.win_rate is not None]
        if len(win_rates) >= 2 and (max(win_rates) - min(win_rates)) > 0.35:
            contradiction_flags.append("win_rate_tension")

        penalty = 8.0 * len(contradiction_flags)
        composite_score = round(max(0.0, (support_strength * 0.45) + (pricing_coherence * 0.35) + (term_coherence * 0.20) - penalty), 2)
        if composite_score < 45:
            continue

        paths.append(
            ConnectedEvidencePath(
                path_id=path_id,
                label=label,
                component_names=[item.component_name for item in components],
                support_strength_score=support_strength,
                pricing_coherence_score=pricing_coherence,
                term_coherence_score=term_coherence,
                composite_score=composite_score,
                recommended_total_contract_value_anchor=median(anchors),
                recommended_term_months=mode_value(term_values),
                recommended_support_tier=mode_value(support_values),
                contradiction_flags=contradiction_flags,
                narrative=f"{label} offers a bounded bridge using {', '.join(item.component_name for item in components)}.",
            )
        )

    paths.sort(key=lambda item: (-item.composite_score, -item.support_strength_score, item.path_id))
    return paths[:3]


def _path_envelope(paths: list[ConnectedEvidencePath], baseline: CommercialRecommendationPackage) -> tuple[float | None, float | None]:
    floor = baseline.recommendation_choice.benchmark_floor_price
    ceiling = baseline.recommendation_choice.benchmark_ceiling_price
    anchors = [item.recommended_total_contract_value_anchor for item in paths if item.recommended_total_contract_value_anchor is not None]
    if not anchors:
        return (floor.total_contract_value if floor else None, ceiling.total_contract_value if ceiling else None)
    lower = min(anchors) * 0.85
    upper = max(anchors) * 1.15
    if floor is not None:
        lower = min(lower, floor.total_contract_value)
    if ceiling is not None:
        upper = max(upper, ceiling.total_contract_value)
    return lower, upper


def validate_multi_hop_output(
    baseline_recommendation: CommercialRecommendationPackage,
    candidate: MultiHopSynthesizedCandidate | None,
    connected_paths: list[ConnectedEvidencePath],
) -> MultiHopValidationResult:
    issues: list[ValidationIssue] = []
    if candidate is None:
        return MultiHopValidationResult(
            status=ValidationStatus.REJECTED,
            accepted=False,
            issues=[ValidationIssue(field_path="candidate", code="missing_candidate", message="Multi-hop synthesis did not return a structured candidate recommendation.")],
            normalized_candidate=None,
            summary="Multi-hop synthesis candidate was missing.",
        )

    path_ids = {path.path_id for path in connected_paths}
    if not candidate.evidence_path_ids:
        issues.append(ValidationIssue(field_path="evidence_path_ids", code="missing_evidence_paths", message="Multi-hop synthesis must cite at least one supporting evidence path."))
    elif not set(candidate.evidence_path_ids).issubset(path_ids):
        issues.append(ValidationIssue(field_path="evidence_path_ids", code="unsupported_evidence_path", message="Multi-hop synthesis referenced evidence paths outside the bounded deterministic set."))

    reused_candidate = replace(
        candidate,
        negotiation_levers=candidate.negotiation_levers or baseline_recommendation.negotiation_levers,
        rationale=candidate.rationale or baseline_recommendation.rationale,
        caveats=candidate.caveats or baseline_recommendation.caveats,
    )
    optimized_validation = validate_optimized_output(
        baseline_recommendation=baseline_recommendation,
        candidate=reused_candidate,
    )
    issues.extend(optimized_validation.issues)

    if candidate.recommendation_mode not in {RecommendationMode.HYBRID_COMPONENT, RecommendationMode.MULTI_HOP_INFERRED}:
        issues.append(ValidationIssue(field_path="recommendation_mode", code="invalid_recommendation_mode", message="Accepted multi-hop recommendations must be labeled as hybrid_component or multi_hop_inferred."))

    if reused_candidate.recommended_price is not None:
        lower, upper = _path_envelope(connected_paths, baseline_recommendation)
        if lower is not None and upper is not None:
            value = reused_candidate.recommended_price.total_contract_value
            if value < lower or value > upper:
                issues.append(ValidationIssue(field_path="recommended_price.total_contract_value", code="outside_path_envelope", message="Synthesized price falls outside the supported connected-evidence envelope."))

    if candidate.uncertainty_summary is None or not candidate.uncertainty_summary.strip():
        issues.append(ValidationIssue(field_path="uncertainty_summary", code="missing_uncertainty_summary", message="Multi-hop synthesis must include an explicit uncertainty summary."))

    hard_errors = [issue for issue in issues if issue.severity == "error"]
    accepted = not hard_errors
    return MultiHopValidationResult(
        status=ValidationStatus.PASSED if accepted else ValidationStatus.REJECTED,
        accepted=accepted,
        issues=issues,
        normalized_candidate=reused_candidate if accepted else None,
        summary="Multi-hop synthesized candidate satisfied deterministic validation checks." if accepted else "Multi-hop synthesized candidate violated deterministic validation checks.",
    )


def merge_multi_hop_candidate(
    baseline: CommercialRecommendationPackage,
    candidate: MultiHopSynthesizedCandidate,
) -> CommercialRecommendationPackage:
    merged_choice = replace(
        baseline.recommendation_choice,
        recommended_price=candidate.recommended_price or baseline.recommendation_choice.recommended_price,
        recommendation_strength=candidate.recommendation_strength or baseline.recommendation_choice.recommendation_strength,
    )
    baseline_escalation = baseline.escalation_guidance
    merged_escalation = EscalationGuidance(
        escalation_required=baseline_escalation.escalation_required or bool(candidate.escalation_required),
        approval_recommended=baseline_escalation.approval_recommended or bool(candidate.approval_recommended),
        reasons=list(dict.fromkeys(baseline_escalation.reasons + list(candidate.escalation_reasons))),
        suggested_actions=list(dict.fromkeys(baseline_escalation.suggested_actions + list(candidate.suggested_actions))),
    )
    return replace(
        baseline,
        recommendation_choice=merged_choice,
        term_recommendation=candidate.term_package or baseline.term_recommendation,
        negotiation_levers=candidate.negotiation_levers or baseline.negotiation_levers,
        escalation_guidance=merged_escalation,
        rationale=candidate.rationale or baseline.rationale,
        caveats=list(dict.fromkeys((candidate.caveats or baseline.caveats) + [candidate.uncertainty_summary])),
    )
