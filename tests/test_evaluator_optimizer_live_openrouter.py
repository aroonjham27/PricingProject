from __future__ import annotations

import pytest

from pricing_foundation import COMMERCIAL_SCENARIOS
from pricing_foundation.evaluator_optimizer import (
    OpenRouterLiveReadyProvider,
    RecommendationEvaluatorOptimizerService,
    load_llm_provider_config,
    render_before_after_summary,
)


@pytest.mark.live_llm
def test_live_openrouter_evaluator_optimizer_smoke():
    config = load_llm_provider_config()
    if not config.has_api_key:
        pytest.skip("OPENROUTER_API_KEY is not configured for live Module 7.5 testing.")

    service = RecommendationEvaluatorOptimizerService(
        provider=OpenRouterLiveReadyProvider(config=config),
        execution_mode="live_openrouter",
    )

    result = service.run_evaluator_optimizer_loop(COMMERCIAL_SCENARIOS["smb_balanced"])
    summary = render_before_after_summary(result)

    assert result.final_recommendation is not None
    assert result.run_metadata.used_live_provider is True
    assert "Baseline Recommendation" in summary
    assert "Final Recommendation" in summary
