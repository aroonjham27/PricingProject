"""Pricing foundation package."""

from .commercial_recommendation import (
    COMMERCIAL_SCENARIOS,
    CommercialRecommendationPackage,
    CommercialRecommendationRequest,
    CommercialRecommendationService,
    PricingPosture,
)
from .evaluator_optimizer import (
    DEFAULT_OPENROUTER_MODEL,
    EvaluatorOptimizerResult,
    FakeRecommendationLLMProvider,
    OpenRouterLiveReadyProvider,
    RecommendationEvaluatorOptimizerService,
    load_llm_provider_config,
    render_before_after_summary,
)
from .multi_hop_recommendation import (
    MULTI_HOP_SCENARIOS,
    FakeMultiHopSynthesisProvider,
    MultiHopRecommendationRequest,
    MultiHopRecommendationResult,
    MultiHopRecommendationService,
    OpenRouterMultiHopSynthesisProvider,
    RecommendationMode,
    render_multi_hop_summary,
)
from .pricing_agent import (
    NormalizedPricingAgentRequest,
    PricingAgentResult,
    PricingAgentRouteSelection,
    PricingAgentRoutingDecision,
    PricingAgentService,
    normalize_pricing_agent_request,
    parse_natural_language_request,
    summarize_pricing_agent_result,
)
from .pricing_engine import (
    PricingRecommendationRequest,
    PricingRecommendationResult,
    PricingRecommendationService,
    SCENARIO_FIXTURES,
    to_serializable,
)
from .semantic import REQUIRED_VIEWS, SEMANTIC_SCHEMA_NAME, initialize_semantic_views
from .schema import EXPECTED_TABLES, SCHEMA_NAME, initialize_schema

__all__ = [
    "COMMERCIAL_SCENARIOS",
    "CommercialRecommendationPackage",
    "CommercialRecommendationRequest",
    "CommercialRecommendationService",
    "DEFAULT_OPENROUTER_MODEL",
    "EXPECTED_TABLES",
    "EvaluatorOptimizerResult",
    "FakeRecommendationLLMProvider",
    "FakeMultiHopSynthesisProvider",
    "MULTI_HOP_SCENARIOS",
    "MultiHopRecommendationRequest",
    "MultiHopRecommendationResult",
    "MultiHopRecommendationService",
    "OpenRouterLiveReadyProvider",
    "OpenRouterMultiHopSynthesisProvider",
    "PricingRecommendationRequest",
    "PricingRecommendationResult",
    "PricingRecommendationService",
    "PricingAgentResult",
    "PricingAgentRouteSelection",
    "PricingAgentRoutingDecision",
    "PricingAgentService",
    "PricingPosture",
    "RecommendationMode",
    "REQUIRED_VIEWS",
    "RecommendationEvaluatorOptimizerService",
    "SCENARIO_FIXTURES",
    "SCHEMA_NAME",
    "SEMANTIC_SCHEMA_NAME",
    "initialize_schema",
    "initialize_semantic_views",
    "load_llm_provider_config",
    "normalize_pricing_agent_request",
    "parse_natural_language_request",
    "render_before_after_summary",
    "render_multi_hop_summary",
    "summarize_pricing_agent_result",
    "to_serializable",
    "NormalizedPricingAgentRequest",
]
