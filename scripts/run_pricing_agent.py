from __future__ import annotations

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pricing_foundation.pricing_agent import PricingAgentService, summarize_pricing_agent_result  # noqa: E402


SCENARIOS = {
    "structured": {
        "customer_segment": "smb",
        "region": "NA",
        "lifecycle_type": "net_new",
        "annual_transactions": 180000,
        "user_count": 85,
        "contract_length_months": 12,
        "product_bundle": "single_product",
        "support_tier": "standard",
        "implementation_complexity": "low",
        "competitor_present": False,
        "competitor_name": None,
        "product_family": "visibility",
    },
    "natural_language": "Need pricing for an SMB net new NA visibility deal with 180k annual transactions, 85 users, a 12-month single-product contract, standard support, and low implementation complexity.",
    "creative": "Need creative pricing for an SMB net new NA visibility deal with 180k annual transactions, 85 users, a 12-month single-product contract, standard support, and low implementation complexity.",
    "insufficient": "Need pricing for an enterprise renewal in EMEA. Support tier is fixed to premium.",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the bounded pricing agent.")
    parser.add_argument(
        "--scenario",
        action="append",
        choices=sorted(SCENARIOS),
        help="Named scenario to run. May be provided multiple times.",
    )
    args = parser.parse_args()
    service = PricingAgentService()
    scenario_names = args.scenario or ["structured", "natural_language", "creative", "insufficient"]
    for scenario_name in scenario_names:
        print(f"=== {scenario_name} ===")
        result = service.run_pricing_agent(SCENARIOS[scenario_name])
        print(summarize_pricing_agent_result(result))
        print()


if __name__ == "__main__":
    main()
