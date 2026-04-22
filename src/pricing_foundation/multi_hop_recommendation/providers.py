from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

from pricing_foundation.commercial_recommendation.contracts import NegotiationLever, TermPackageRecommendation
from pricing_foundation.evaluator_optimizer import RecommendationProviderError
from pricing_foundation.evaluator_optimizer.contracts import ProviderMetadata, ProviderMode
from pricing_foundation.evaluator_optimizer.providers import OpenRouterLiveReadyProvider
from pricing_foundation.pricing_engine import to_serializable
from pricing_foundation.pricing_engine.contracts import PricePoint

from .contracts import (
    MultiHopSynthesisInput,
    MultiHopSynthesizedCandidate,
    MultiHopSynthesisOutput,
    RecommendationMode,
)


class MultiHopSynthesisProvider(ABC):
    @abstractmethod
    def synthesize(self, synthesis_input: MultiHopSynthesisInput) -> MultiHopSynthesisOutput | object:
        raise NotImplementedError


class StubMultiHopSynthesisProvider(MultiHopSynthesisProvider):
    def __init__(
        self,
        response: MultiHopSynthesisOutput | object | Callable[[MultiHopSynthesisInput], MultiHopSynthesisOutput | object],
    ) -> None:
        self._response = response

    def synthesize(self, synthesis_input: MultiHopSynthesisInput) -> MultiHopSynthesisOutput | object:
        if callable(self._response):
            return self._response(synthesis_input)
        return self._response


class FakeMultiHopSynthesisProvider(MultiHopSynthesisProvider):
    def synthesize(self, synthesis_input: MultiHopSynthesisInput) -> MultiHopSynthesisOutput:
        baseline = synthesis_input.baseline_recommendation
        candidate = MultiHopSynthesizedCandidate(
            recommended_price=baseline.recommendation_choice.recommended_price,
            recommendation_strength="cautious" if baseline.reliability.score < 60 else baseline.recommendation_choice.recommendation_strength,
            term_package=baseline.term_recommendation,
            negotiation_levers=baseline.negotiation_levers,
            rationale=list(baseline.rationale) + ["Multi-hop synthesis preserved the deterministic baseline while widening the explanation set."],
            caveats=list(baseline.caveats),
            escalation_required=baseline.escalation_guidance.escalation_required,
            approval_recommended=baseline.escalation_guidance.approval_recommended,
            escalation_reasons=baseline.escalation_guidance.reasons,
            suggested_actions=baseline.escalation_guidance.suggested_actions,
            evidence_path_ids=[path.path_id for path in synthesis_input.connected_evidence_paths[:2]],
            recommendation_mode=RecommendationMode.MULTI_HOP_INFERRED,
            uncertainty_summary="Connected component evidence helps explain the recommendation, but the direct analog base remains thinner than ideal.",
        )
        return MultiHopSynthesisOutput(
            summary="Fake provider returned a bounded multi-hop synthesis candidate.",
            candidate=candidate,
            provider_metadata=ProviderMetadata(provider_name="fake_multi_hop_provider", provider_mode=ProviderMode.FAKE),
        )


class OpenRouterMultiHopSynthesisProvider(OpenRouterLiveReadyProvider, MultiHopSynthesisProvider):
    def _build_messages(self, synthesis_input: MultiHopSynthesisInput) -> list[dict[str, str]]:
        return [
            {
                "role": "system",
                "content": (
                    "You are synthesizing a bounded B2B pricing recommendation from a deterministic evidence set. "
                    "Use only the provided baseline recommendation, evidence gaps, component benchmarks, and connected evidence paths. "
                    "Do not invent benchmark facts or weaken escalation. Return only valid JSON. "
                    "Use recommendation_mode only from: hybrid_component, multi_hop_inferred."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "execution_mode": synthesis_input.execution_mode,
                        "exploration_notes": synthesis_input.exploration_notes,
                        "baseline_recommendation": to_serializable(synthesis_input.baseline_recommendation),
                        "eligibility_assessment": to_serializable(synthesis_input.eligibility_assessment),
                        "evidence_gap_findings": to_serializable(synthesis_input.evidence_gap_findings),
                        "component_benchmarks": to_serializable(synthesis_input.component_benchmarks),
                        "connected_evidence_paths": to_serializable(synthesis_input.connected_evidence_paths),
                    },
                    sort_keys=True,
                ),
            },
        ]

    def _response_format(self) -> dict[str, Any]:
        lever_schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "lever_name": {"type": "string"},
                "lever_type": {"type": "string"},
                "expected_price_effect": {"type": "string"},
                "benchmark_basis": {"type": "string"},
                "rationale": {"type": "string"},
                "blocked_by_constraint": {"type": "boolean"},
            },
            "required": ["lever_name", "lever_type", "expected_price_effect", "benchmark_basis", "rationale", "blocked_by_constraint"],
        }
        price_point_schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "annualized_value": {"type": "number"},
                "implementation_fee": {"type": "number"},
                "total_contract_value": {"type": "number"},
            },
            "required": ["annualized_value", "implementation_fee", "total_contract_value"],
        }
        term_package_schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "recommended_contract_length_months": {"type": ["integer", "null"]},
                "recommended_support_tier": {"type": ["string", "null"]},
                "implementation_fee_guidance": {"type": ["number", "null"]},
                "recommended_price_hold_months": {"type": ["integer", "null"]},
                "recommended_overage_policy": {"type": ["string", "null"]},
                "recommended_volume_commitment": {"type": ["string", "null"]},
                "recommended_renewal_uplift_pct": {"type": ["number", "null"]},
                "confidence": {"type": "string"},
                "notes": {"type": "array", "items": {"type": "string"}},
                "constrained_fields": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "recommended_contract_length_months",
                "recommended_support_tier",
                "implementation_fee_guidance",
                "recommended_price_hold_months",
                "recommended_overage_policy",
                "recommended_volume_commitment",
                "recommended_renewal_uplift_pct",
                "confidence",
                "notes",
                "constrained_fields",
            ],
        }
        candidate_schema = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "recommended_price": {"anyOf": [price_point_schema, {"type": "null"}]},
                "recommendation_strength": {"type": ["string", "null"]},
                "term_package": {"anyOf": [term_package_schema, {"type": "null"}]},
                "negotiation_levers": {"type": ["array", "null"], "items": lever_schema},
                "rationale": {"type": ["array", "null"], "items": {"type": "string"}},
                "caveats": {"type": ["array", "null"], "items": {"type": "string"}},
                "escalation_required": {"type": ["boolean", "null"]},
                "approval_recommended": {"type": ["boolean", "null"]},
                "escalation_reasons": {"type": "array", "items": {"type": "string"}},
                "suggested_actions": {"type": "array", "items": {"type": "string"}},
                "evidence_path_ids": {"type": "array", "items": {"type": "string"}},
                "recommendation_mode": {"type": "string", "enum": ["hybrid_component", "multi_hop_inferred"]},
                "uncertainty_summary": {"type": "string"},
            },
            "required": [
                "recommended_price",
                "recommendation_strength",
                "term_package",
                "negotiation_levers",
                "rationale",
                "caveats",
                "escalation_required",
                "approval_recommended",
                "escalation_reasons",
                "suggested_actions",
                "evidence_path_ids",
                "recommendation_mode",
                "uncertainty_summary",
            ],
        }
        return {
            "type": "json_schema",
            "json_schema": {
                "name": "pricing_multi_hop_synthesis",
                "strict": True,
                "schema": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "summary": {"type": "string"},
                        "candidate": {"anyOf": [candidate_schema, {"type": "null"}]},
                    },
                    "required": ["summary", "candidate"],
                },
            },
        }

    def _parse_price_point(self, payload: dict[str, Any] | None) -> PricePoint | None:
        if payload is None:
            return None
        return PricePoint(
            annualized_value=float(payload["annualized_value"]),
            implementation_fee=float(payload["implementation_fee"]),
            total_contract_value=float(payload["total_contract_value"]),
        )

    def _parse_term_package(self, payload: dict[str, Any] | None) -> TermPackageRecommendation | None:
        if payload is None:
            return None
        return TermPackageRecommendation(
            recommended_contract_length_months=int(payload["recommended_contract_length_months"]) if payload.get("recommended_contract_length_months") is not None else None,
            recommended_support_tier=str(payload["recommended_support_tier"]) if payload.get("recommended_support_tier") is not None else None,
            implementation_fee_guidance=float(payload["implementation_fee_guidance"]) if payload.get("implementation_fee_guidance") is not None else None,
            recommended_price_hold_months=int(payload["recommended_price_hold_months"]) if payload.get("recommended_price_hold_months") is not None else None,
            recommended_overage_policy=str(payload["recommended_overage_policy"]) if payload.get("recommended_overage_policy") is not None else None,
            recommended_volume_commitment=str(payload["recommended_volume_commitment"]) if payload.get("recommended_volume_commitment") is not None else None,
            recommended_renewal_uplift_pct=float(payload["recommended_renewal_uplift_pct"]) if payload.get("recommended_renewal_uplift_pct") is not None else None,
            confidence=str(payload["confidence"]),
            notes=[str(item) for item in payload.get("notes", [])],
            constrained_fields=[str(item) for item in payload.get("constrained_fields", [])],
        )

    def _parse_negotiation_levers(self, payload: list[dict[str, Any]] | None) -> list[NegotiationLever] | None:
        if payload is None:
            return None
        return [
            NegotiationLever(
                lever_name=str(item["lever_name"]),
                lever_type=str(item["lever_type"]),
                expected_price_effect=str(item["expected_price_effect"]),
                benchmark_basis=str(item["benchmark_basis"]),
                rationale=str(item["rationale"]),
                blocked_by_constraint=bool(item.get("blocked_by_constraint", False)),
            )
            for item in payload
        ]

    def _parse_output(self, payload: dict[str, Any], metadata: ProviderMetadata) -> MultiHopSynthesisOutput:
        candidate_payload = payload.get("candidate")
        candidate = None
        if candidate_payload is not None:
            candidate = MultiHopSynthesizedCandidate(
                recommended_price=self._parse_price_point(candidate_payload.get("recommended_price")),
                recommendation_strength=str(candidate_payload["recommendation_strength"]) if candidate_payload.get("recommendation_strength") is not None else None,
                term_package=self._parse_term_package(candidate_payload.get("term_package")),
                negotiation_levers=self._parse_negotiation_levers(candidate_payload.get("negotiation_levers")),
                rationale=[str(item) for item in candidate_payload.get("rationale", [])] if candidate_payload.get("rationale") is not None else None,
                caveats=[str(item) for item in candidate_payload.get("caveats", [])] if candidate_payload.get("caveats") is not None else None,
                escalation_required=bool(candidate_payload["escalation_required"]) if candidate_payload.get("escalation_required") is not None else None,
                approval_recommended=bool(candidate_payload["approval_recommended"]) if candidate_payload.get("approval_recommended") is not None else None,
                escalation_reasons=[str(item) for item in candidate_payload.get("escalation_reasons", [])],
                suggested_actions=[str(item) for item in candidate_payload.get("suggested_actions", [])],
                evidence_path_ids=[str(item) for item in candidate_payload.get("evidence_path_ids", [])],
                recommendation_mode=RecommendationMode(candidate_payload["recommendation_mode"]),
                uncertainty_summary=str(candidate_payload["uncertainty_summary"]) if candidate_payload.get("uncertainty_summary") is not None else None,
            )
        return MultiHopSynthesisOutput(
            summary=str(payload["summary"]),
            candidate=candidate,
            provider_metadata=metadata,
        )

    def stream_synthesize(self, synthesis_input: MultiHopSynthesisInput):
        accumulated_content: list[str] = []
        saw_reasoning = False
        final_usage: dict[str, Any] | None = None
        last_finish_reason: str | None = None

        for chunk in self._request_chat_completion_stream(self._build_messages(synthesis_input), self._response_format()):
            if chunk.get("comment"):
                yield {"type": "progress", "message": chunk["comment"]}
                continue
            if chunk.get("done"):
                continue
            if "error" in chunk:
                raise RecommendationProviderError(str(chunk["error"].get("message", "Streaming provider returned an error chunk.")))

            choice = (chunk.get("choices") or [{}])[0]
            delta = choice.get("delta") or {}
            last_finish_reason = choice.get("finish_reason") or last_finish_reason
            final_usage = chunk.get("usage") or final_usage

            reasoning_details = delta.get("reasoning_details")
            if reasoning_details:
                saw_reasoning = True
                text_parts: list[str] = []
                if isinstance(reasoning_details, list):
                    for item in reasoning_details:
                        if isinstance(item, dict):
                            if isinstance(item.get("text"), str):
                                text_parts.append(item["text"])
                            elif isinstance(item.get("content"), str):
                                text_parts.append(item["content"])
                yield {
                    "type": "reasoning",
                    "text": "".join(text_parts).strip(),
                    "has_reasoning": True,
                }

            content = delta.get("content")
            text = ""
            if isinstance(content, str):
                text = content
            elif isinstance(content, list):
                parts: list[str] = []
                for item in content:
                    if isinstance(item, dict):
                        if isinstance(item.get("text"), str):
                            parts.append(item["text"])
                        elif item.get("type") == "text" and isinstance(item.get("content"), str):
                            parts.append(item["content"])
                text = "".join(parts)

            if text:
                accumulated_content.append(text)
                yield {"type": "content", "text": text}

        raw_text = "".join(accumulated_content).strip()
        if not raw_text:
            raise RecommendationProviderResponseError("OpenRouter streaming response did not include any final content.")

        parsed_payload = self._parse_json_text(raw_text)
        metadata = ProviderMetadata(
            provider_name="openrouter",
            provider_mode=ProviderMode.LIVE_READY,
            model_name=self.config.openrouter_model,
            raw_status=(last_finish_reason or "stream_complete") + (";reasoning_details_present" if saw_reasoning else ""),
        )
        output = self._parse_output(parsed_payload, metadata)
        yield {
            "type": "final",
            "output": output,
            "usage": final_usage,
        }

    def synthesize(self, synthesis_input: MultiHopSynthesisInput) -> MultiHopSynthesisOutput | object:
        response_payload = self._request_chat_completion(self._build_messages(synthesis_input), self._response_format())
        content, message = self._extract_message_text(response_payload)
        metadata = self._provider_metadata(response_payload, message)
        return self._parse_output(self._parse_json_text(content), metadata)
