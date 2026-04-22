from .config import DEFAULT_OPENROUTER_BASE_URL, DEFAULT_OPENROUTER_MODEL, LLMProviderConfig, load_llm_provider_config
from .contracts import (
    EvaluationFinding,
    EvaluatorDisposition,
    EvaluatorOptimizerResult,
    EvaluatorOutput,
    FinalDecision,
    OptimizedRecommendationCandidate,
    OptimizedOutputValidationResult,
    OptimizerOutput,
    ProviderMetadata,
    ProviderMode,
    ValidationIssue,
    ValidationStatus,
)
from .providers import FakeRecommendationLLMProvider, OpenRouterLiveReadyProvider, RecommendationLLMProvider, StubRecommendationLLMProvider
from .providers import RecommendationProviderError, RecommendationProviderResponseError, RecommendationProviderSetupError
from .service import RecommendationEvaluatorOptimizerService
from .summary import render_before_after_summary
from .validation import validate_optimized_output

__all__ = [
    "DEFAULT_OPENROUTER_BASE_URL",
    "DEFAULT_OPENROUTER_MODEL",
    "EvaluationFinding",
    "EvaluatorDisposition",
    "EvaluatorOptimizerResult",
    "EvaluatorOutput",
    "FakeRecommendationLLMProvider",
    "FinalDecision",
    "LLMProviderConfig",
    "OpenRouterLiveReadyProvider",
    "OptimizedRecommendationCandidate",
    "OptimizedOutputValidationResult",
    "OptimizerOutput",
    "ProviderMetadata",
    "ProviderMode",
    "RecommendationEvaluatorOptimizerService",
    "RecommendationLLMProvider",
    "RecommendationProviderError",
    "RecommendationProviderResponseError",
    "RecommendationProviderSetupError",
    "StubRecommendationLLMProvider",
    "ValidationIssue",
    "ValidationStatus",
    "load_llm_provider_config",
    "render_before_after_summary",
    "validate_optimized_output",
]
