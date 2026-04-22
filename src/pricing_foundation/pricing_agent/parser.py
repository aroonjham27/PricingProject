from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import fields
from typing import Any

from pricing_foundation.commercial_recommendation.contracts import (
    CommercialPolicyConfig,
    CommercialRecommendationRequest,
    PricingPosture,
    RecommendationConstraints,
)
from pricing_foundation.pricing_engine.contracts import (
    CustomerSegment,
    ImplementationComplexity,
    LifecycleType,
    PricingRecommendationRequest,
    ProductBundle,
    SalesRegion,
    SupportTier,
)

from .contracts import (
    NormalizedPricingAgentRequest,
    PricingAgentInputSource,
)

_CRITICAL_FIELDS = [
    "customer_segment",
    "region",
    "lifecycle_type",
    "contract_length_months",
    "product_bundle",
    "support_tier",
    "implementation_complexity",
]

_PRODUCT_FAMILY_PATTERNS: dict[str, tuple[str, ...]] = {
    "visibility": ("visibility",),
    "compliance": ("compliance", "trade compliance"),
    "analytics": ("analytics",),
    "execution": ("execution",),
    "planning": ("planning",),
}


def _normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _parse_scaled_int(raw_value: str) -> int | None:
    token = raw_value.strip().lower().replace(",", "")
    multiplier = 1
    if token.endswith("k"):
        multiplier = 1_000
        token = token[:-1]
    elif token.endswith("m"):
        multiplier = 1_000_000
        token = token[:-1]
    try:
        return int(float(token) * multiplier)
    except ValueError:
        return None


def _extract_pattern(pattern: str, text: str, flags: int = re.IGNORECASE) -> str | None:
    match = re.search(pattern, text, flags)
    if not match:
        return None
    return match.group(1)


def _detect_enum_value(text: str, candidates: dict[str, str]) -> str | None:
    for value, patterns in candidates.items():
        for pattern in patterns.split("|"):
            if re.search(rf"\b{pattern}\b", text, re.IGNORECASE):
                return value
    return None


def _build_constraints(payload: Mapping[str, Any]) -> RecommendationConstraints:
    raw_constraints = payload.get("constraints", {})
    if not isinstance(raw_constraints, Mapping):
        raw_constraints = {}
    fixed_support = raw_constraints.get("fixed_support_tier")
    return RecommendationConstraints(
        fixed_term_months=int(raw_constraints["fixed_term_months"]) if raw_constraints.get("fixed_term_months") is not None else None,
        fixed_support_tier=SupportTier(fixed_support) if fixed_support is not None else None,
        implementation_scope_fixed=bool(raw_constraints.get("implementation_scope_fixed", False)),
        must_keep_bundle_shape=bool(raw_constraints.get("must_keep_bundle_shape", False)),
        max_total_contract_value=float(raw_constraints["max_total_contract_value"]) if raw_constraints.get("max_total_contract_value") is not None else None,
    )


def _build_policy_config(payload: Mapping[str, Any]) -> CommercialPolicyConfig:
    raw_config = payload.get("policy_config", {})
    if not isinstance(raw_config, Mapping):
        raw_config = {}
    allowed_fields = {item.name for item in fields(CommercialPolicyConfig)}
    filtered: dict[str, Any] = {}
    for key, value in raw_config.items():
        if key not in allowed_fields:
            continue
        filtered[key] = value
    return CommercialPolicyConfig(**filtered)


def _build_structured_parsed_fields(payload: Mapping[str, Any]) -> dict[str, Any]:
    deal_payload = payload.get("deal_request", payload)
    if not isinstance(deal_payload, Mapping):
        return {}
    parsed = {key: deal_payload.get(key) for key in deal_payload}
    if isinstance(payload.get("constraints"), Mapping):
        parsed["constraints"] = dict(payload["constraints"])
    return parsed


def _infer_product_family(text: str) -> str | None:
    for family, patterns in _PRODUCT_FAMILY_PATTERNS.items():
        for pattern in patterns:
            if re.search(rf"\b{re.escape(pattern)}\b", text, re.IGNORECASE):
                return family
    return None


def parse_natural_language_request(text: str) -> tuple[dict[str, Any], list[str]]:
    normalized_text = _normalize_space(text)
    lower = normalized_text.lower()
    parsed: dict[str, Any] = {}
    notes: list[str] = []

    customer_segment = _detect_enum_value(
        lower,
        {
            "smb": "smb|small business",
            "mid_market": "mid[- ]market",
            "enterprise": "enterprise",
            "strategic": "strategic",
        },
    )
    if customer_segment:
        parsed["customer_segment"] = customer_segment

    region = _detect_enum_value(
        lower,
        {
            "NA": "na|north america",
            "EMEA": "emea",
            "APAC": "apac|asia pacific",
            "LATAM": "latam|latin america",
        },
    )
    if region:
        parsed["region"] = region

    lifecycle = _detect_enum_value(
        lower,
        {
            "net_new": "net new|new logo",
            "renewal": "renewal|renew",
            "expansion": "expansion|upsell|cross[- ]sell",
        },
    )
    if lifecycle:
        parsed["lifecycle_type"] = lifecycle

    support = _detect_enum_value(
        lower,
        {
            "standard": "standard support|standard",
            "premium": "premium support|premium",
            "enterprise": "enterprise support",
        },
    )
    if support:
        parsed["support_tier"] = support

    complexity = _detect_enum_value(
        lower,
        {
            "low": "low complexity|simple implementation|low implementation",
            "medium": "medium complexity|moderate implementation|medium implementation",
            "high": "high complexity|complex implementation|high implementation",
        },
    )
    if complexity:
        parsed["implementation_complexity"] = complexity

    bundle = _detect_enum_value(
        lower,
        {
            "single_product": "single product|single-product",
            "bundle": "bundle|bundled|multi-product",
        },
    )
    if bundle:
        parsed["product_bundle"] = bundle

    months = _extract_pattern(r"(\d+)\s*[- ]?month", lower)
    years = _extract_pattern(r"(\d+)\s*[- ]?year", lower)
    if months:
        parsed["contract_length_months"] = int(months)
    elif years:
        parsed["contract_length_months"] = int(years) * 12

    transaction_token = _extract_pattern(r"(\d[\d,\.]*[km]?)\s*(?:annual\s*)?(?:transactions|txns|txn)", lower)
    if transaction_token:
        transactions = _parse_scaled_int(transaction_token)
        if transactions is not None:
            parsed["annual_transactions"] = transactions

    user_token = _extract_pattern(r"(\d[\d,\.]*[km]?)\s*(?:users|seats)", lower)
    if user_token:
        users = _parse_scaled_int(user_token)
        if users is not None:
            parsed["user_count"] = users

    if re.search(r"\bcreative pricing\b|\bexploratory pricing\b|\bmulti-hop\b|\bmore exploratory\b", lower):
        parsed["creative_pricing_requested"] = True
    if re.search(r"\boverride multi-hop\b|\bforce multi-hop\b", lower):
        parsed["multi_hop_override_requested"] = True
    if re.search(r"\boptimi[sz]e\b|\breview recommendation\b|\brefine pricing\b", lower):
        parsed["live_optimization_requested"] = True

    if re.search(r"\bcompetitor\b|\bcompetitive\b|\bagainst\b", lower):
        parsed["competitor_present"] = True
    competitor_name = _extract_pattern(r"(?:competitor named|against|competing with)\s+([a-z0-9][a-z0-9 \-_]{1,40})", lower)
    if competitor_name:
        parsed["competitor_name"] = competitor_name.strip(" .")

    product_family = _infer_product_family(lower)
    if product_family:
        parsed["product_family"] = product_family

    constraints: dict[str, Any] = {}
    fixed_term_months = _extract_pattern(r"(?:must keep|keep|fixed)\s+(\d+)\s*[- ]?month\s+term", lower)
    fixed_term_years = _extract_pattern(r"(?:must keep|keep|fixed)\s+(\d+)\s*[- ]?year\s+term", lower)
    if fixed_term_months:
        constraints["fixed_term_months"] = int(fixed_term_months)
    elif fixed_term_years:
        constraints["fixed_term_months"] = int(fixed_term_years) * 12

    fixed_support = _extract_pattern(r"(?:must keep|keep|fixed)\s+(standard|premium|enterprise)\s+support", lower)
    if fixed_support:
        constraints["fixed_support_tier"] = fixed_support

    if re.search(r"\bimplementation scope cannot change\b|\bimplementation scope is fixed\b", lower):
        constraints["implementation_scope_fixed"] = True

    if constraints:
        parsed["constraints"] = constraints

    if "customer_segment" not in parsed and re.search(r"\bcustomer\b", lower):
        notes.append("Customer segment was mentioned generically but not extracted into a supported segment value.")
    if "contract_length_months" not in parsed and re.search(r"\bterm\b", lower):
        notes.append("A contract term was referenced but not in an explicit month or year form.")

    return parsed, notes


def _build_pricing_request(parsed_fields: Mapping[str, Any]) -> PricingRecommendationRequest:
    request_payload = {
        "customer_segment": parsed_fields["customer_segment"],
        "region": parsed_fields["region"],
        "lifecycle_type": parsed_fields["lifecycle_type"],
        "contract_length_months": parsed_fields["contract_length_months"],
        "product_bundle": parsed_fields["product_bundle"],
        "support_tier": parsed_fields["support_tier"],
        "implementation_complexity": parsed_fields["implementation_complexity"],
        "annual_transactions": parsed_fields.get("annual_transactions"),
        "user_count": parsed_fields.get("user_count"),
        "competitor_present": parsed_fields.get("competitor_present"),
        "competitor_name": parsed_fields.get("competitor_name"),
        "product_family": parsed_fields.get("product_family"),
        "requested_comparable_count": int(parsed_fields.get("requested_comparable_count", 15)),
    }
    return PricingRecommendationRequest.from_dict(request_payload)


def _missing_required_fields(parsed_fields: Mapping[str, Any]) -> list[str]:
    missing = [field_name for field_name in _CRITICAL_FIELDS if parsed_fields.get(field_name) in (None, "")]
    if parsed_fields.get("annual_transactions") is None and parsed_fields.get("user_count") is None:
        missing.append("scale_driver")
    return missing


def normalize_pricing_agent_request(
    raw_request: PricingRecommendationRequest | CommercialRecommendationRequest | Mapping[str, Any] | str,
) -> NormalizedPricingAgentRequest:
    if isinstance(raw_request, CommercialRecommendationRequest):
        return NormalizedPricingAgentRequest(
            input_source=PricingAgentInputSource.STRUCTURED,
            raw_input_text=None,
            parsed_fields={
                "deal_request": raw_request.deal_request,
                "pricing_posture": raw_request.pricing_posture.value,
            },
            deal_request=raw_request.deal_request,
            commercial_request=raw_request,
            creative_pricing_requested=False,
            multi_hop_override_requested=False,
            live_optimization_requested=False,
            exploration_notes=None,
            missing_required_fields=[],
            normalization_notes=[],
        )

    if isinstance(raw_request, PricingRecommendationRequest):
        commercial_request = CommercialRecommendationRequest(deal_request=raw_request)
        return NormalizedPricingAgentRequest(
            input_source=PricingAgentInputSource.STRUCTURED,
            raw_input_text=None,
            parsed_fields={"deal_request": raw_request},
            deal_request=raw_request,
            commercial_request=commercial_request,
            creative_pricing_requested=False,
            multi_hop_override_requested=False,
            live_optimization_requested=False,
            exploration_notes=None,
            missing_required_fields=[],
            normalization_notes=[],
        )

    if isinstance(raw_request, str):
        parsed_fields, notes = parse_natural_language_request(raw_request)
        missing = _missing_required_fields(parsed_fields)
        deal_request = None if missing else _build_pricing_request(parsed_fields)
        constraints_payload = parsed_fields.get("constraints", {})
        payload_for_config = {"constraints": constraints_payload}
        commercial_request = None
        if deal_request is not None:
            commercial_request = CommercialRecommendationRequest(
                deal_request=deal_request,
                constraints=_build_constraints(payload_for_config),
            )
        return NormalizedPricingAgentRequest(
            input_source=PricingAgentInputSource.NATURAL_LANGUAGE,
            raw_input_text=raw_request,
            parsed_fields=parsed_fields,
            deal_request=deal_request,
            commercial_request=commercial_request,
            creative_pricing_requested=bool(parsed_fields.get("creative_pricing_requested", False)),
            multi_hop_override_requested=bool(parsed_fields.get("multi_hop_override_requested", False)),
            live_optimization_requested=bool(parsed_fields.get("live_optimization_requested", False)),
            exploration_notes=None,
            missing_required_fields=missing,
            normalization_notes=notes,
        )

    if not isinstance(raw_request, Mapping):
        raise TypeError("Pricing agent request must be a structured payload, pricing request object, or natural-language string.")

    parsed_fields = _build_structured_parsed_fields(raw_request)
    missing = _missing_required_fields(parsed_fields)
    deal_request = None if missing else _build_pricing_request(parsed_fields)
    commercial_request = None
    if deal_request is not None:
        pricing_posture = PricingPosture(raw_request.get("pricing_posture", PricingPosture.BALANCED.value))
        commercial_request = CommercialRecommendationRequest(
            deal_request=deal_request,
            pricing_posture=pricing_posture,
            policy_config=_build_policy_config(raw_request),
            constraints=_build_constraints(raw_request),
        )

    return NormalizedPricingAgentRequest(
        input_source=PricingAgentInputSource.STRUCTURED,
        raw_input_text=None,
        parsed_fields=parsed_fields,
        deal_request=deal_request,
        commercial_request=commercial_request,
        creative_pricing_requested=bool(raw_request.get("creative_pricing_requested", False)),
        multi_hop_override_requested=bool(raw_request.get("multi_hop_override_requested", False)),
        live_optimization_requested=bool(raw_request.get("live_optimization_requested", False)),
        exploration_notes=str(raw_request.get("exploration_notes")) if raw_request.get("exploration_notes") is not None else None,
        missing_required_fields=missing,
        normalization_notes=[],
    )
