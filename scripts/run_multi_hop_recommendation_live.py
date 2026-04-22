from __future__ import annotations

import argparse
import json
from pathlib import Path

from pricing_foundation import MULTI_HOP_SCENARIOS, to_serializable
from pricing_foundation.commercial_recommendation import CommercialRecommendationRequest, PricingPosture
from pricing_foundation.evaluator_optimizer import RecommendationProviderSetupError, load_llm_provider_config
from pricing_foundation.multi_hop_recommendation import (
    MultiHopRecommendationRequest,
    MultiHopRecommendationService,
    OpenRouterMultiHopSynthesisProvider,
    render_multi_hop_summary,
)
from pricing_foundation.pricing_engine.contracts import PricingRecommendationRequest


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Module 8 multi-hop pricing synthesis with the configured OpenRouter provider.")
    parser.add_argument("--scenario", choices=sorted(MULTI_HOP_SCENARIOS.keys()), default="smb_creative")
    parser.add_argument("--request-file", type=Path, help="Optional JSON file with a multi-hop request payload.")
    parser.add_argument("--creative", action="store_true", help="Force creative multi-hop analysis even when direct analog reliability is strong.")
    parser.add_argument("--override", action="store_true", help="Force multi-hop override mode explicitly.")
    parser.add_argument("--json", action="store_true", help="Also print the full structured result as JSON.")
    return parser.parse_args()


def load_request(path: Path | None, scenario_name: str, creative: bool, override: bool) -> MultiHopRecommendationRequest:
    if path is None:
        base = MULTI_HOP_SCENARIOS[scenario_name]
        return MultiHopRecommendationRequest(
            commercial_request=base.commercial_request,
            creative_pricing_requested=creative or base.creative_pricing_requested,
            multi_hop_override_requested=override or base.multi_hop_override_requested,
            exploration_notes=base.exploration_notes,
        )

    payload = json.loads(path.read_text(encoding="utf-8"))
    deal_payload = payload.get("deal_request", payload)
    posture = PricingPosture(payload.get("pricing_posture", PricingPosture.BALANCED.value))
    commercial_request = CommercialRecommendationRequest(
        deal_request=PricingRecommendationRequest.from_dict(deal_payload),
        pricing_posture=posture,
    )
    return MultiHopRecommendationRequest(
        commercial_request=commercial_request,
        creative_pricing_requested=creative or bool(payload.get("creative_pricing_requested", False)),
        multi_hop_override_requested=override or bool(payload.get("multi_hop_override_requested", False)),
        exploration_notes=payload.get("exploration_notes"),
    )


def main() -> None:
    args = parse_args()
    config = load_llm_provider_config()
    provider = OpenRouterMultiHopSynthesisProvider(config=config)
    service = MultiHopRecommendationService(
        synthesis_provider=provider,
        execution_mode="live_openrouter_multi_hop",
    )
    try:
        request = load_request(args.request_file, args.scenario, args.creative, args.override)
        result = service.generate_multi_hop_decision_ready_recommendation(request)
    except RecommendationProviderSetupError as exc:
        raise SystemExit(str(exc))

    print(render_multi_hop_summary(result))
    if args.json:
        print()
        print(json.dumps(to_serializable(result), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
