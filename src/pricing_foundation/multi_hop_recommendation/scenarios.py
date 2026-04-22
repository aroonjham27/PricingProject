from __future__ import annotations

from pricing_foundation.commercial_recommendation import COMMERCIAL_SCENARIOS

from .contracts import MultiHopRecommendationRequest


MULTI_HOP_SCENARIOS: dict[str, MultiHopRecommendationRequest] = {
    "smb_creative": MultiHopRecommendationRequest(
        commercial_request=COMMERCIAL_SCENARIOS["smb_balanced"],
        creative_pricing_requested=True,
        exploration_notes="Explore connected component evidence even if direct analog support is decent.",
    ),
    "enterprise_creative": MultiHopRecommendationRequest(
        commercial_request=COMMERCIAL_SCENARIOS["enterprise_value_max"],
        creative_pricing_requested=True,
        exploration_notes="Stress-test multi-hop synthesis for a high-value renewal package.",
    ),
    "moderate_optional": MultiHopRecommendationRequest(
        commercial_request=COMMERCIAL_SCENARIOS["expansion_bundle_increase"],
    ),
}
