from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from pricing_foundation.pricing_engine.contracts import (
    PricePoint,
    PricingRecommendationRequest,
    PricingRecommendationResult,
    RecommendationStatus,
    ReliabilityAssessment,
    ReliabilityTier,
    SupportTier,
)


class PricingPosture(str, Enum):
    CONSERVATIVE_WIN_ORIENTED = "conservative_win_oriented"
    BALANCED = "balanced"
    VALUE_MAXIMIZING = "value_maximizing"


@dataclass(frozen=True)
class CommercialPolicyConfig:
    minimum_reliability_tier_for_direct_use: ReliabilityTier = ReliabilityTier.MEDIUM
    minimum_reliability_score_for_direct_use: float = 60.0
    approval_threshold_total_contract_value: float | None = None
    flag_wide_band_spread_pct: float = 0.90
    high_implementation_fee_ratio: float = 0.35


@dataclass(frozen=True)
class RecommendationConstraints:
    fixed_term_months: int | None = None
    fixed_support_tier: SupportTier | None = None
    implementation_scope_fixed: bool = False
    must_keep_bundle_shape: bool = False
    max_total_contract_value: float | None = None


@dataclass(frozen=True)
class CommercialScenarioVariant:
    label: str
    deal_request: PricingRecommendationRequest
    pricing_posture: PricingPosture | None = None


@dataclass(frozen=True)
class CommercialRecommendationRequest:
    deal_request: PricingRecommendationRequest
    pricing_posture: PricingPosture = PricingPosture.BALANCED
    scenario_variants: list[CommercialScenarioVariant] = field(default_factory=list)
    policy_config: CommercialPolicyConfig = field(default_factory=CommercialPolicyConfig)
    constraints: RecommendationConstraints = field(default_factory=RecommendationConstraints)


@dataclass(frozen=True)
class RecommendationChoice:
    recommended_price: PricePoint | None
    benchmark_floor_price: PricePoint | None
    benchmark_target_price: PricePoint | None
    benchmark_ceiling_price: PricePoint | None
    bounded_within_benchmark: bool
    recommendation_strength: str


@dataclass(frozen=True)
class AppliedPostureResult:
    pricing_posture: PricingPosture
    requested_price: PricePoint | None
    reliability_adjusted_price: PricePoint | None
    posture_shift_direction: str
    posture_shift_pct_vs_benchmark_target: float | None
    explanation: str


@dataclass(frozen=True)
class GuardrailFinding:
    code: str
    severity: str
    message: str
    affected_field: str | None = None


@dataclass(frozen=True)
class EscalationGuidance:
    escalation_required: bool
    approval_recommended: bool
    reasons: list[str]
    suggested_actions: list[str]


@dataclass(frozen=True)
class TermPackageRecommendation:
    recommended_contract_length_months: int | None
    recommended_support_tier: str | None
    implementation_fee_guidance: float | None
    recommended_price_hold_months: int | None
    recommended_overage_policy: str | None
    recommended_volume_commitment: str | None
    recommended_renewal_uplift_pct: float | None
    confidence: str
    notes: list[str]
    constrained_fields: list[str]


@dataclass(frozen=True)
class NegotiationLever:
    lever_name: str
    lever_type: str
    expected_price_effect: str
    benchmark_basis: str
    rationale: str
    blocked_by_constraint: bool = False


@dataclass(frozen=True)
class ScenarioComparisonResult:
    label: str
    status: RecommendationStatus
    pricing_posture: PricingPosture
    recommended_total_contract_value: float | None
    benchmark_target_total_contract_value: float | None
    reliability_score: float
    reliability_tier: ReliabilityTier
    recommended_contract_length_months: int | None
    recommended_support_tier: str | None
    price_delta_vs_baseline: float | None
    reliability_delta_vs_baseline: float
    notable_tradeoffs: list[str]


@dataclass(frozen=True)
class CommercialRecommendationPackage:
    status: RecommendationStatus
    request: CommercialRecommendationRequest
    benchmark_facts: PricingRecommendationResult
    recommendation_choice: RecommendationChoice
    applied_posture: AppliedPostureResult
    term_recommendation: TermPackageRecommendation
    negotiation_levers: list[NegotiationLever]
    guardrail_findings: list[GuardrailFinding]
    escalation_guidance: EscalationGuidance
    scenario_comparisons: list[ScenarioComparisonResult]
    reliability: ReliabilityAssessment
    rationale: list[str]
    caveats: list[str]
