from __future__ import annotations

import argparse
import json
from pathlib import Path

from pricing_foundation import COMMERCIAL_SCENARIOS, to_serializable
from pricing_foundation.commercial_recommendation import CommercialRecommendationRequest, PricingPosture
from pricing_foundation.evaluator_optimizer import (
    OpenRouterLiveReadyProvider,
    RecommendationEvaluatorOptimizerService,
    RecommendationProviderSetupError,
    load_llm_provider_config,
    render_before_after_summary,
)
from pricing_foundation.pricing_engine.contracts import PricingRecommendationRequest


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Module 7.5 evaluator-optimizer loop against OpenRouter.")
    parser.add_argument("--scenario", choices=sorted(COMMERCIAL_SCENARIOS.keys()), default="smb_balanced")
    parser.add_argument("--request-file", type=Path, help="Optional JSON file with a structured request payload.")
    parser.add_argument("--json", action="store_true", help="Also print the full structured result as JSON.")
    return parser.parse_args()


def load_commercial_request(request_file: Path | None, scenario_name: str) -> CommercialRecommendationRequest:
    if request_file is None:
        return COMMERCIAL_SCENARIOS[scenario_name]

    payload = json.loads(request_file.read_text(encoding="utf-8"))
    deal_payload = payload.get("deal_request", payload)
    pricing_posture = PricingPosture(payload.get("pricing_posture", PricingPosture.BALANCED.value))
    return CommercialRecommendationRequest(
        deal_request=PricingRecommendationRequest.from_dict(deal_payload),
        pricing_posture=pricing_posture,
    )


def main() -> None:
    args = parse_args()
    config = load_llm_provider_config()
    provider = OpenRouterLiveReadyProvider(config=config)
    service = RecommendationEvaluatorOptimizerService(
        provider=provider,
        execution_mode="live_openrouter",
    )
    try:
        request = load_commercial_request(args.request_file, args.scenario)
        result = service.run_evaluator_optimizer_loop(request)
    except RecommendationProviderSetupError as exc:
        raise SystemExit(str(exc))

    print(render_before_after_summary(result))
    if args.json:
        print()
        print(json.dumps(to_serializable(result), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
