from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pricing_foundation import to_serializable  # noqa: E402
from pricing_foundation.commercial_recommendation import COMMERCIAL_SCENARIOS, CommercialRecommendationService  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run deterministic commercial recommendation scenarios.")
    parser.add_argument(
        "--scenario",
        action="append",
        dest="scenarios",
        choices=sorted(COMMERCIAL_SCENARIOS.keys()),
        help="Specific commercial scenario name to run. Repeat to run multiple scenarios.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    service = CommercialRecommendationService()
    scenario_names = args.scenarios or [
        "smb_balanced",
        "smb_win_oriented",
        "term_comparison_12_vs_36",
    ]

    payload = {}
    for scenario_name in scenario_names:
        result = service.generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS[scenario_name])
        payload[scenario_name] = to_serializable(result)

    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
