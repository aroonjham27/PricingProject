from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from pricing_foundation import COMMERCIAL_SCENARIOS, to_serializable
from pricing_foundation.commercial_recommendation import CommercialRecommendationService
from pricing_foundation.commercial_recommendation.contracts import EscalationGuidance, GuardrailFinding
from pricing_foundation.pricing_engine.contracts import ReliabilityAssessment, ReliabilityTier


OUTPUT_PATH = Path(__file__).resolve().parents[1] / "data" / "faux" / "module6_low_reliability_smb_balanced.json"


def main() -> None:
    service = CommercialRecommendationService()
    baseline = service.generate_decision_ready_recommendation(COMMERCIAL_SCENARIOS["smb_balanced"])

    faux_reliability = ReliabilityAssessment(
        tier=ReliabilityTier.LOW,
        score=57.4,
        factor_scores={
            "comparable_count": 12.0,
            "match_strength": 10.8,
            "pricing_completeness": 11.5,
            "lifecycle_match": 10.0,
            "bundle_match": 5.0,
            "input_completeness": 5.0,
            "term_support": 3.1,
        },
        rationale=[
            "Comparable deal count remains usable but thinner than ideal for direct use.",
            "Top comparable quality is directionally good, but the broader benchmark support is softer.",
            "Pricing completeness is acceptable but weaker than a firm benchmark recommendation would normally require.",
        ],
    )

    faux_benchmark = replace(
        baseline.benchmark_facts,
        reliability=faux_reliability,
        key_influences=list(baseline.benchmark_facts.key_influences)
        + [
            "Reliability was manually reduced in this faux fixture to simulate thinner evidence and slightly weaker benchmark support."
        ],
    )

    faux_guardrails = list(baseline.guardrail_findings) + [
        GuardrailFinding(
            code="low_reliability_score",
            severity="caution",
            message="Benchmark reliability score is below the normal direct-use threshold in this faux fixture.",
            affected_field="reliability",
        ),
        GuardrailFinding(
            code="thin_term_support",
            severity="caution",
            message="Term-package evidence is directionally useful but not strong enough for unreviewed direct use.",
            affected_field="term_package",
        ),
    ]

    faux_escalation = EscalationGuidance(
        escalation_required=True,
        approval_recommended=True,
        reasons=[
            "Reliability score is slightly below the normal threshold for direct use.",
            "This faux fixture is intended to simulate a recommendation that should receive human review before use.",
        ],
        suggested_actions=[
            "Review benchmark support before sending the recommendation externally.",
            "Consider whether a more conservative pricing posture is appropriate.",
        ],
    )

    faux_package = replace(
        baseline,
        benchmark_facts=faux_benchmark,
        reliability=faux_reliability,
        guardrail_findings=faux_guardrails,
        escalation_guidance=faux_escalation,
        rationale=list(baseline.rationale)
        + [
            "This faux fixture intentionally lowers reliability so the evaluator-optimizer loop can be exercised against a mildly caution-worthy recommendation."
        ],
        caveats=list(baseline.caveats)
        + [
            "Faux data: reliability has been reduced intentionally for controlled evaluator-optimizer testing."
        ],
    )

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(to_serializable(faux_package), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    print(
        json.dumps(
            {
                "output_path": str(OUTPUT_PATH),
                "reliability_tier": faux_package.reliability.tier.value,
                "reliability_score": faux_package.reliability.score,
                "guardrail_codes": [finding.code for finding in faux_package.guardrail_findings],
                "escalation_required": faux_package.escalation_guidance.escalation_required,
                "approval_recommended": faux_package.escalation_guidance.approval_recommended,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
