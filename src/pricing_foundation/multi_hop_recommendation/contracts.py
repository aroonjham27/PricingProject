from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from pricing_foundation.commercial_recommendation.contracts import (
    CommercialRecommendationPackage,
    CommercialRecommendationRequest,
    NegotiationLever,
    TermPackageRecommendation,
)
from pricing_foundation.evaluator_optimizer.contracts import ProviderMetadata, ValidationIssue, ValidationStatus
from pricing_foundation.pricing_engine.contracts import PricePoint, ReliabilityTier


class MultiHopEligibilityDecision(str, Enum):
    AUTO_TRIGGER = "auto_trigger"
    SUGGEST_ONLY = "suggest_only"
    INACTIVE = "inactive"
    EXPLICIT_RUN = "explicit_run"


class RecommendationMode(str, Enum):
    DIRECT_ANALOG = "direct_analog"
    HYBRID_COMPONENT = "hybrid_component"
    MULTI_HOP_INFERRED = "multi_hop_inferred"


class MultiHopOutcome(str, Enum):
    INACTIVE_BASELINE_KEPT = "inactive_baseline_kept"
    SUGGESTED_NOT_RUN = "suggested_not_run"
    SYNTHESIZED_ACCEPTED = "synthesized_accepted"
    SYNTHESIZED_REJECTED_BASELINE_KEPT = "synthesized_rejected_baseline_kept"
    PROVIDER_FAILURE_BASELINE_KEPT = "provider_failure_baseline_kept"


class MultiHopStreamEventType(str, Enum):
    WORKFLOW_STARTED = "workflow_started"
    BASELINE_READY = "baseline_ready"
    ELIGIBILITY_ASSESSED = "eligibility_assessed"
    EVIDENCE_CONSTRUCTED = "evidence_constructed"
    LIVE_CALL_STARTED = "live_call_started"
    PROVIDER_PROGRESS = "provider_progress"
    PROVIDER_REASONING = "provider_reasoning"
    PROVIDER_CONTENT = "provider_content"
    VALIDATION_STARTED = "validation_started"
    VALIDATION_COMPLETED = "validation_completed"
    FALLBACK_TRIGGERED = "fallback_triggered"
    FINAL_RESULT = "final_result"
    WORKFLOW_FAILED = "workflow_failed"


@dataclass(frozen=True)
class MultiHopRecommendationRequest:
    commercial_request: CommercialRecommendationRequest
    creative_pricing_requested: bool = False
    multi_hop_override_requested: bool = False
    exploration_notes: str | None = None


@dataclass(frozen=True)
class MultiHopStreamEvent:
    event_type: MultiHopStreamEventType
    stage: str
    message: str
    payload: dict[str, Any] | None = None


@dataclass(frozen=True)
class MultiHopEligibilityAssessment:
    decision: MultiHopEligibilityDecision
    reasons: list[str]
    reliability_tier: ReliabilityTier
    reliability_score: float
    explicit_request: bool
    benchmark_status: str


@dataclass(frozen=True)
class EvidenceGapFinding:
    code: str
    severity: str
    summary: str
    observed_value: float | None = None
    threshold: float | None = None


@dataclass(frozen=True)
class ComponentBenchmark:
    component_name: str
    component_value: str
    total_cohort_size: int
    benchmark_ready_count: int
    won_count: int
    support_strength_score: float
    win_rate: float | None
    median_total_contract_value: float | None
    median_annualized_value: float | None
    median_discount_pct: float | None
    common_term_months: int | None
    common_support_tier: str | None
    avg_pricing_completeness_pct: float | None
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ConnectedEvidencePath:
    path_id: str
    label: str
    component_names: list[str]
    support_strength_score: float
    pricing_coherence_score: float
    term_coherence_score: float
    composite_score: float
    recommended_total_contract_value_anchor: float | None
    recommended_term_months: int | None
    recommended_support_tier: str | None
    contradiction_flags: list[str]
    narrative: str


@dataclass(frozen=True)
class MultiHopSynthesisInput:
    baseline_recommendation: CommercialRecommendationPackage
    eligibility_assessment: MultiHopEligibilityAssessment
    evidence_gap_findings: list[EvidenceGapFinding]
    component_benchmarks: list[ComponentBenchmark]
    connected_evidence_paths: list[ConnectedEvidencePath]
    execution_mode: str
    exploration_notes: str | None = None


@dataclass(frozen=True)
class MultiHopSynthesizedCandidate:
    recommended_price: PricePoint | None = None
    recommendation_strength: str | None = None
    term_package: TermPackageRecommendation | None = None
    negotiation_levers: list[NegotiationLever] | None = None
    rationale: list[str] | None = None
    caveats: list[str] | None = None
    escalation_required: bool | None = None
    approval_recommended: bool | None = None
    escalation_reasons: list[str] = field(default_factory=list)
    suggested_actions: list[str] = field(default_factory=list)
    evidence_path_ids: list[str] = field(default_factory=list)
    recommendation_mode: RecommendationMode = RecommendationMode.MULTI_HOP_INFERRED
    uncertainty_summary: str | None = None


@dataclass(frozen=True)
class MultiHopSynthesisOutput:
    summary: str
    candidate: MultiHopSynthesizedCandidate | None
    provider_metadata: ProviderMetadata


@dataclass(frozen=True)
class MultiHopValidationResult:
    status: ValidationStatus
    accepted: bool
    issues: list[ValidationIssue]
    normalized_candidate: MultiHopSynthesizedCandidate | None
    summary: str


@dataclass(frozen=True)
class MultiHopRunMetadata:
    execution_mode: str
    used_live_provider: bool
    multi_hop_attempted: bool
    trigger_state: str
    explicit_request: bool
    suggested_only: bool


@dataclass(frozen=True)
class MultiHopRecommendationResult:
    baseline_recommendation: CommercialRecommendationPackage
    eligibility_assessment: MultiHopEligibilityAssessment
    evidence_gap_findings: list[EvidenceGapFinding]
    component_benchmarks: list[ComponentBenchmark]
    connected_evidence_paths: list[ConnectedEvidencePath]
    synthesis_output: MultiHopSynthesisOutput | None
    validation_result: MultiHopValidationResult | None
    final_recommendation: CommercialRecommendationPackage
    final_recommendation_mode: RecommendationMode
    outcome: MultiHopOutcome
    acceptance_reason: str
    provider_metadata: ProviderMetadata | None
    run_metadata: MultiHopRunMetadata
