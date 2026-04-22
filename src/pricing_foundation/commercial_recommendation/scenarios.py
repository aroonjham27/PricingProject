from __future__ import annotations

from pricing_foundation.pricing_engine.scenarios import SCENARIO_FIXTURES

from .contracts import (
    CommercialRecommendationRequest,
    CommercialScenarioVariant,
    PricingPosture,
    RecommendationConstraints,
)
from .logic import clone_request_with_updates


COMMERCIAL_SCENARIOS: dict[str, CommercialRecommendationRequest] = {
    "smb_balanced": CommercialRecommendationRequest(
        deal_request=SCENARIO_FIXTURES["smb_net_new_low_complexity"],
        pricing_posture=PricingPosture.BALANCED,
    ),
    "smb_win_oriented": CommercialRecommendationRequest(
        deal_request=SCENARIO_FIXTURES["smb_net_new_low_complexity"],
        pricing_posture=PricingPosture.CONSERVATIVE_WIN_ORIENTED,
    ),
    "enterprise_value_max": CommercialRecommendationRequest(
        deal_request=SCENARIO_FIXTURES["enterprise_renewal_multi_year"],
        pricing_posture=PricingPosture.VALUE_MAXIMIZING,
    ),
    "expansion_bundle_increase": CommercialRecommendationRequest(
        deal_request=SCENARIO_FIXTURES["expansion_bundle_medium_complexity"],
        pricing_posture=PricingPosture.BALANCED,
    ),
    "constrained_fixed_term_and_support": CommercialRecommendationRequest(
        deal_request=SCENARIO_FIXTURES["mid_market_net_new_competitor"],
        pricing_posture=PricingPosture.BALANCED,
        constraints=RecommendationConstraints(
            fixed_term_months=12,
            fixed_support_tier=SCENARIO_FIXTURES["mid_market_net_new_competitor"].support_tier,
            implementation_scope_fixed=True,
        ),
    ),
    "term_comparison_12_vs_36": CommercialRecommendationRequest(
        deal_request=SCENARIO_FIXTURES["mid_market_net_new_competitor"],
        pricing_posture=PricingPosture.BALANCED,
        scenario_variants=[
            CommercialScenarioVariant(
                label="36_month_term",
                deal_request=clone_request_with_updates(
                    SCENARIO_FIXTURES["mid_market_net_new_competitor"],
                    contract_length_months=36,
                ),
            )
        ],
    ),
    "mid_market_balanced": CommercialRecommendationRequest(
        deal_request=SCENARIO_FIXTURES["mid_market_net_new_competitor"],
        pricing_posture=PricingPosture.BALANCED,
    ),
}
