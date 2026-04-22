from __future__ import annotations

import pytest

from pricing_foundation import MULTI_HOP_SCENARIOS
from pricing_foundation.evaluator_optimizer import load_llm_provider_config
from pricing_foundation.multi_hop_recommendation import (
    MultiHopRecommendationService,
    OpenRouterMultiHopSynthesisProvider,
    render_multi_hop_summary,
)


@pytest.mark.live_llm
def test_live_openrouter_multi_hop_smoke():
    config = load_llm_provider_config()
    if not config.has_api_key:
        pytest.skip("OPENROUTER_API_KEY is not configured for live Module 8 testing.")

    service = MultiHopRecommendationService(
        synthesis_provider=OpenRouterMultiHopSynthesisProvider(config=config),
        execution_mode="live_openrouter_multi_hop",
    )

    result = service.generate_multi_hop_decision_ready_recommendation(MULTI_HOP_SCENARIOS["smb_creative"])
    summary = render_multi_hop_summary(result)

    assert result.final_recommendation is not None
    assert result.run_metadata.used_live_provider is True
    assert "Multi-Hop Status" in summary
    assert "Final Recommendation" in summary
