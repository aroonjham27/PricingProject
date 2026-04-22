from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from pricing_foundation.commercial_recommendation.contracts import (
    CommercialRecommendationPackage,
    NegotiationLever,
    TermPackageRecommendation,
)
from pricing_foundation.pricing_engine.contracts import PricePoint


class ProviderMode(str, Enum):
    FAKE = "fake"
    STUB = "stub"
    LIVE_READY = "live_ready"


class EvaluatorDisposition(str, Enum):
    APPROVE_BASELINE = "approve_baseline"
    OPTIMIZE = "optimize"
    ESCALATE = "escalate"


class ValidationStatus(str, Enum):
    PASSED = "passed"
    REJECTED = "rejected"
    ERROR = "error"


class FinalDecision(str, Enum):
    BASELINE_ACCEPTED = "baseline_accepted"
    OPTIMIZED_ACCEPTED = "optimized_accepted"
    OPTIMIZED_REJECTED_BASELINE_KEPT = "optimized_rejected_baseline_kept"
    PROVIDER_FAILURE_BASELINE_KEPT = "provider_failure_baseline_kept"


@dataclass(frozen=True)
class ProviderMetadata:
    provider_name: str
    provider_mode: ProviderMode
    model_name: str | None = None
    attempt_count: int = 1
    raw_status: str = "ok"


@dataclass(frozen=True)
class EvaluatorInput:
    baseline_recommendation: CommercialRecommendationPackage
    execution_mode: str


@dataclass(frozen=True)
class EvaluationFinding:
    category: str
    score: float
    assessment: str
    summary: str


@dataclass(frozen=True)
class EvaluatorOutput:
    disposition: EvaluatorDisposition
    should_optimize: bool
    overall_summary: str
    findings: list[EvaluationFinding]
    strengths: list[str]
    weaknesses: list[str]
    suggested_improvements: list[str]
    provider_metadata: ProviderMetadata


@dataclass(frozen=True)
class OptimizerInput:
    baseline_recommendation: CommercialRecommendationPackage
    evaluator_output: EvaluatorOutput
    execution_mode: str


@dataclass(frozen=True)
class OptimizedRecommendationCandidate:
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


@dataclass(frozen=True)
class OptimizerOutput:
    summary: str
    candidate: OptimizedRecommendationCandidate | None
    provider_metadata: ProviderMetadata


@dataclass(frozen=True)
class ValidationIssue:
    field_path: str
    code: str
    message: str
    severity: str = "error"


@dataclass(frozen=True)
class OptimizedOutputValidationResult:
    status: ValidationStatus
    accepted: bool
    issues: list[ValidationIssue]
    normalized_candidate: OptimizedRecommendationCandidate | None
    summary: str


@dataclass(frozen=True)
class RunMetadata:
    execution_mode: str
    used_live_provider: bool
    optimization_attempted: bool
    baseline_preserved: bool


@dataclass(frozen=True)
class EvaluatorOptimizerResult:
    baseline_recommendation: CommercialRecommendationPackage
    evaluator_output: EvaluatorOutput | None
    optimizer_output: OptimizerOutput | None
    validation_result: OptimizedOutputValidationResult | None
    final_recommendation: CommercialRecommendationPackage
    final_decision: FinalDecision
    acceptance_reason: str
    evaluator_provider_metadata: ProviderMetadata | None
    optimizer_provider_metadata: ProviderMetadata | None
    run_metadata: RunMetadata
