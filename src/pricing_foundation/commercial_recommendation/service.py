from __future__ import annotations

from pricing_foundation.pricing_engine import PricingRecommendationService
from pricing_foundation.pricing_engine.contracts import PricingRecommendationResult, RecommendationStatus

from .contracts import (
    AppliedPostureResult,
    CommercialRecommendationPackage,
    CommercialRecommendationRequest,
    EscalationGuidance,
    GuardrailFinding,
    PricingPosture,
    RecommendationChoice,
    ScenarioComparisonResult,
    TermPackageRecommendation,
)
from .logic import (
    apply_guardrails_and_policy_checks,
    apply_pricing_posture,
    build_escalation_guidance,
    build_rationale,
    build_scenario_comparison,
    identify_negotiation_levers,
    recommend_term_package,
)


class CommercialRecommendationService:
    def __init__(self, benchmark_service: PricingRecommendationService | None = None) -> None:
        self.benchmark_service = benchmark_service or PricingRecommendationService()

    def _get_benchmark_result(self, deal_request) -> PricingRecommendationResult:
        return self.benchmark_service.generate_pricing_recommendation(deal_request)

    def build_recommendation_package(
        self,
        benchmark_result: PricingRecommendationResult,
        commercial_request: CommercialRecommendationRequest,
    ) -> CommercialRecommendationPackage:
        posture_result = self.apply_pricing_posture(benchmark_result, commercial_request.pricing_posture)
        term_package = self.recommend_term_package(
            commercial_request.deal_request,
            benchmark_result,
            commercial_request.constraints,
        )
        recommendation_choice, guardrail_findings = self.apply_guardrails_and_policy_checks(
            benchmark_result,
            posture_result,
            term_package,
            commercial_request.policy_config,
            commercial_request.constraints,
        )
        escalation_guidance = self._build_escalation_guidance(
            benchmark_result,
            recommendation_choice,
            guardrail_findings,
            commercial_request.policy_config,
        )
        rationale, caveats = build_rationale(
            benchmark_result,
            posture_result,
            term_package,
            recommendation_choice,
            escalation_guidance.reasons,
        )

        return CommercialRecommendationPackage(
            status=benchmark_result.status,
            request=commercial_request,
            benchmark_facts=benchmark_result,
            recommendation_choice=recommendation_choice,
            applied_posture=posture_result,
            term_recommendation=term_package,
            negotiation_levers=self.identify_negotiation_levers(
                commercial_request.deal_request,
                term_package,
                commercial_request.constraints,
            ),
            guardrail_findings=guardrail_findings,
            escalation_guidance=escalation_guidance,
            scenario_comparisons=[],
            reliability=benchmark_result.reliability,
            rationale=rationale,
            caveats=caveats,
        )

    def apply_pricing_posture(
        self,
        benchmark_result: PricingRecommendationResult,
        pricing_posture: PricingPosture,
    ) -> AppliedPostureResult:
        return apply_pricing_posture(benchmark_result, pricing_posture)

    def apply_guardrails_and_policy_checks(
        self,
        benchmark_result: PricingRecommendationResult,
        posture_result: AppliedPostureResult,
        term_package: TermPackageRecommendation,
        policy_config,
        constraints,
    ) -> tuple[RecommendationChoice, list[GuardrailFinding]]:
        return apply_guardrails_and_policy_checks(
            benchmark_result,
            posture_result,
            term_package,
            policy_config,
            constraints,
        )

    def recommend_term_package(self, deal_request, benchmark_result, constraints) -> TermPackageRecommendation:
        return recommend_term_package(deal_request, benchmark_result, constraints)

    def identify_negotiation_levers(self, deal_request, term_package, constraints):
        return identify_negotiation_levers(deal_request, term_package, constraints)

    def _build_escalation_guidance(
        self,
        benchmark_result: PricingRecommendationResult,
        recommendation_choice: RecommendationChoice,
        guardrail_findings: list[GuardrailFinding],
        policy_config,
    ) -> EscalationGuidance:
        reasons, suggested_actions, escalation_required, approval_recommended = build_escalation_guidance(
            benchmark_result,
            recommendation_choice,
            guardrail_findings,
            policy_config,
        )
        return EscalationGuidance(
            escalation_required=escalation_required,
            approval_recommended=approval_recommended,
            reasons=reasons,
            suggested_actions=suggested_actions,
        )

    def compare_pricing_scenarios(
        self,
        baseline_package: CommercialRecommendationPackage,
        scenario_variants,
    ) -> list[ScenarioComparisonResult]:
        comparisons: list[ScenarioComparisonResult] = []
        for variant in scenario_variants:
            variant_request = CommercialRecommendationRequest(
                deal_request=variant.deal_request,
                pricing_posture=variant.pricing_posture or baseline_package.request.pricing_posture,
                scenario_variants=[],
                policy_config=baseline_package.request.policy_config,
                constraints=baseline_package.request.constraints,
            )
            variant_package = self._build_single_recommendation(variant_request)
            comparisons.append(
                build_scenario_comparison(
                    baseline_package=baseline_package,
                    variant_package=variant_package,
                    label=variant.label,
                    pricing_posture=variant_request.pricing_posture,
                )
            )
        return comparisons

    def _build_single_recommendation(self, commercial_request: CommercialRecommendationRequest) -> CommercialRecommendationPackage:
        benchmark_result = self._get_benchmark_result(commercial_request.deal_request)
        return self.build_recommendation_package(benchmark_result, commercial_request)

    def generate_decision_ready_recommendation(
        self,
        commercial_request: CommercialRecommendationRequest,
    ) -> CommercialRecommendationPackage:
        package = self._build_single_recommendation(commercial_request)
        scenario_comparisons = self.compare_pricing_scenarios(package, commercial_request.scenario_variants)
        return CommercialRecommendationPackage(
            status=package.status,
            request=package.request,
            benchmark_facts=package.benchmark_facts,
            recommendation_choice=package.recommendation_choice,
            applied_posture=package.applied_posture,
            term_recommendation=package.term_recommendation,
            negotiation_levers=package.negotiation_levers,
            guardrail_findings=package.guardrail_findings,
            escalation_guidance=package.escalation_guidance,
            scenario_comparisons=scenario_comparisons,
            reliability=package.reliability,
            rationale=package.rationale,
            caveats=package.caveats,
        )
