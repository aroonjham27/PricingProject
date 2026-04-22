from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from pricing_foundation.commercial_recommendation.contracts import CommercialRecommendationPackage, CommercialRecommendationRequest
from pricing_foundation.evaluator_optimizer.contracts import EvaluatorOptimizerResult
from pricing_foundation.multi_hop_recommendation.contracts import MultiHopRecommendationResult, RecommendationMode
from pricing_foundation.pricing_engine.contracts import PricingRecommendationRequest


class PricingAgentInputSource(str, Enum):
    STRUCTURED = "structured"
    NATURAL_LANGUAGE = "natural_language"


class PricingAgentRoutingDecision(str, Enum):
    DIRECT_RECOMMENDATION = "direct_recommendation"
    LIVE_OPTIMIZED_RECOMMENDATION = "live_optimized_recommendation"
    MULTI_HOP_RECOMMENDATION = "multi_hop_recommendation"
    INSUFFICIENT_INPUT = "insufficient_input"


class PricingAgentFinalMode(str, Enum):
    DIRECT_ANALOG = "direct_analog"
    OPTIMIZED_DIRECT = "optimized_direct"
    HYBRID_COMPONENT = "hybrid_component"
    MULTI_HOP_INFERRED = "multi_hop_inferred"
    INSUFFICIENT_INPUT = "insufficient_input"


@dataclass(frozen=True)
class PricingAgentRouteSelection:
    decision: PricingAgentRoutingDecision
    reasons: list[str]
    used_live_optimization: bool = False
    used_multi_hop: bool = False
    exploratory: bool = False


@dataclass(frozen=True)
class PricingAgentMissingInformation:
    missing_required_fields: list[str]
    insufficient_input: bool
    suggested_next_fields: list[str]
    guidance: list[str]


@dataclass(frozen=True)
class MultiHopSuggestionMetadata:
    suggested: bool
    reasons: list[str]


@dataclass(frozen=True)
class NormalizedPricingAgentRequest:
    input_source: PricingAgentInputSource
    raw_input_text: str | None
    parsed_fields: dict[str, Any]
    deal_request: PricingRecommendationRequest | None
    commercial_request: CommercialRecommendationRequest | None
    creative_pricing_requested: bool
    multi_hop_override_requested: bool
    live_optimization_requested: bool
    exploration_notes: str | None
    missing_required_fields: list[str]
    normalization_notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PricingAgentResult:
    normalized_request: NormalizedPricingAgentRequest
    routing_decision: PricingAgentRouteSelection
    missing_information: PricingAgentMissingInformation | None
    baseline_recommendation: CommercialRecommendationPackage | None
    evaluator_optimizer_result: EvaluatorOptimizerResult | None
    multi_hop_result: MultiHopRecommendationResult | None
    final_recommendation: CommercialRecommendationPackage | None
    final_recommendation_mode: PricingAgentFinalMode
    reliability_tier: str | None
    reliability_score: float | None
    escalation_required: bool | None
    approval_recommended: bool | None
    multi_hop_suggestion: MultiHopSuggestionMetadata | None
    trace_notes: list[str]
