from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any
from urllib import error, request

from pricing_foundation.commercial_recommendation.contracts import NegotiationLever, TermPackageRecommendation
from pricing_foundation.pricing_engine import to_serializable
from pricing_foundation.pricing_engine.contracts import PricePoint

from .config import LLMProviderConfig
from .contracts import (
    EvaluationFinding,
    EvaluatorDisposition,
    EvaluatorInput,
    EvaluatorOutput,
    OptimizedRecommendationCandidate,
    OptimizerInput,
    OptimizerOutput,
    ProviderMetadata,
    ProviderMode,
)


class RecommendationProviderError(RuntimeError):
    pass


class RecommendationProviderSetupError(RecommendationProviderError):
    pass


class RecommendationProviderResponseError(RecommendationProviderError):
    pass


class RecommendationLLMProvider(ABC):
    @abstractmethod
    def evaluate(self, evaluator_input: EvaluatorInput) -> EvaluatorOutput | object:
        raise NotImplementedError

    @abstractmethod
    def optimize(self, optimizer_input: OptimizerInput) -> OptimizerOutput | object:
        raise NotImplementedError


class StubRecommendationLLMProvider(RecommendationLLMProvider):
    def __init__(
        self,
        evaluate_response: EvaluatorOutput | object | Callable[[EvaluatorInput], EvaluatorOutput | object],
        optimize_response: OptimizerOutput | object | Callable[[OptimizerInput], OptimizerOutput | object] | None = None,
    ) -> None:
        self._evaluate_response = evaluate_response
        self._optimize_response = optimize_response

    def evaluate(self, evaluator_input: EvaluatorInput) -> EvaluatorOutput | object:
        if callable(self._evaluate_response):
            return self._evaluate_response(evaluator_input)
        return self._evaluate_response

    def optimize(self, optimizer_input: OptimizerInput) -> OptimizerOutput | object:
        if callable(self._optimize_response):
            return self._optimize_response(optimizer_input)
        return self._optimize_response


class FakeRecommendationLLMProvider(RecommendationLLMProvider):
    def evaluate(self, evaluator_input: EvaluatorInput) -> EvaluatorOutput:
        baseline = evaluator_input.baseline_recommendation
        reliability_score = baseline.reliability.score
        guardrail_count = len(baseline.guardrail_findings)
        should_optimize = reliability_score < 80 or guardrail_count > 0
        disposition = EvaluatorDisposition.OPTIMIZE if should_optimize else EvaluatorDisposition.APPROVE_BASELINE

        findings = [
            EvaluationFinding(
                category="evidence_alignment",
                score=round(reliability_score, 2),
                assessment="strong" if reliability_score >= 80 else "mixed",
                summary="Baseline recommendation remains anchored to deterministic benchmark facts.",
            ),
            EvaluationFinding(
                category="guardrail_compliance",
                score=100.0 if guardrail_count == 0 else 70.0,
                assessment="clean" if guardrail_count == 0 else "flagged",
                summary="Guardrails are present in the baseline package and should be preserved in any refinement.",
            ),
        ]

        weaknesses = []
        suggested = []
        if should_optimize:
            weaknesses.append("Recommendation framing can be tightened without altering deterministic benchmark facts.")
            suggested.append("Refine explanation quality and term-package framing while keeping deterministic constraints intact.")

        return EvaluatorOutput(
            disposition=disposition,
            should_optimize=should_optimize,
            overall_summary="Baseline package is acceptable." if not should_optimize else "Baseline package is usable but could benefit from a constrained refinement pass.",
            findings=findings,
            strengths=[
                "Deterministic benchmark facts are present and traceable.",
                "Escalation and guardrail signals are already structured.",
            ],
            weaknesses=weaknesses,
            suggested_improvements=suggested,
            provider_metadata=ProviderMetadata(
                provider_name="fake_recommendation_provider",
                provider_mode=ProviderMode.FAKE,
                model_name=None,
            ),
        )

    def optimize(self, optimizer_input: OptimizerInput) -> OptimizerOutput:
        baseline = optimizer_input.baseline_recommendation
        term = baseline.term_recommendation
        candidate = OptimizedRecommendationCandidate(
            recommended_price=baseline.recommendation_choice.recommended_price,
            recommendation_strength=baseline.recommendation_choice.recommendation_strength,
            term_package=TermPackageRecommendation(
                recommended_contract_length_months=term.recommended_contract_length_months,
                recommended_support_tier=term.recommended_support_tier,
                implementation_fee_guidance=term.implementation_fee_guidance,
                recommended_price_hold_months=term.recommended_price_hold_months,
                recommended_overage_policy=term.recommended_overage_policy,
                recommended_volume_commitment=term.recommended_volume_commitment,
                recommended_renewal_uplift_pct=term.recommended_renewal_uplift_pct,
                confidence=term.confidence,
                notes=list(term.notes) + ["Optimizer kept the baseline term package and only refined recommendation framing."],
                constrained_fields=list(term.constrained_fields),
            ),
            negotiation_levers=list(baseline.negotiation_levers),
            rationale=list(baseline.rationale) + ["Refinement pass preserved all deterministic benchmark facts and guardrails."],
            caveats=list(baseline.caveats),
            escalation_required=baseline.escalation_guidance.escalation_required,
            approval_recommended=baseline.escalation_guidance.approval_recommended,
            escalation_reasons=list(baseline.escalation_guidance.reasons),
            suggested_actions=list(baseline.escalation_guidance.suggested_actions),
        )
        return OptimizerOutput(
            summary="Generated a safe refinement candidate that preserves baseline pricing and benchmark evidence.",
            candidate=candidate,
            provider_metadata=ProviderMetadata(
                provider_name="fake_recommendation_provider",
                provider_mode=ProviderMode.FAKE,
                model_name=None,
            ),
        )


class OpenRouterLiveReadyProvider(RecommendationLLMProvider):
    def __init__(
        self,
        config: LLMProviderConfig,
        transport: Callable[[str, dict[str, Any], dict[str, str], float], dict[str, Any]] | None = None,
    ) -> None:
        self.config = config
        self.transport = transport or self._default_transport

    def _require_live_config(self) -> None:
        if not self.config.has_api_key:
            raise RecommendationProviderSetupError(
                "OPENROUTER_API_KEY is not configured for live Module 7.5 execution."
            )

    def _build_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.config.openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost",
            "X-Title": "Pricing Foundation",
        }

    def _default_transport(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
        timeout_seconds: float,
    ) -> dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(url=url, data=data, headers=headers, method="POST")
        opener = request.build_opener(request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            response_body = exc.read().decode("utf-8", errors="replace")
            raise RecommendationProviderResponseError(
                f"OpenRouter request failed with HTTP {exc.code}: {response_body[:500]}"
            ) from exc
        except error.URLError as exc:
            raise RecommendationProviderResponseError(
                f"OpenRouter request could not be completed: {exc.reason}"
            ) from exc
        except json.JSONDecodeError as exc:
            raise RecommendationProviderResponseError(
                "OpenRouter returned a non-JSON response."
            ) from exc

    def _request_chat_completion(
        self,
        messages: list[dict[str, str]],
        response_format: dict[str, Any],
    ) -> dict[str, Any]:
        self._require_live_config()
        url = f"{self.config.openrouter_base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": self.config.openrouter_model,
            "messages": messages,
            "temperature": 0,
            "response_format": response_format,
        }
        last_error: RecommendationProviderError | None = None
        for attempt in range(1, self.config.llm_max_retries + 2):
            try:
                return self.transport(
                    url=url,
                    payload=payload,
                    headers=self._build_headers(),
                    timeout_seconds=self.config.llm_timeout_seconds,
                )
            except RecommendationProviderError as exc:
                last_error = exc
                if attempt > self.config.llm_max_retries:
                    break
        assert last_error is not None
        raise last_error

    def _request_chat_completion_stream(
        self,
        messages: list[dict[str, str]],
        response_format: dict[str, Any],
    ):
        self._require_live_config()
        url = f"{self.config.openrouter_base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": self.config.openrouter_model,
            "messages": messages,
            "temperature": 0,
            "response_format": response_format,
            "stream": True,
        }
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(url=url, data=data, headers=self._build_headers(), method="POST")
        opener = request.build_opener(request.ProxyHandler({}))

        try:
            if self.config.llm_stream_timeout_seconds is None:
                response = opener.open(req)
            else:
                response = opener.open(req, timeout=self.config.llm_stream_timeout_seconds)
        except error.HTTPError as exc:
            response_body = exc.read().decode("utf-8", errors="replace")
            raise RecommendationProviderResponseError(
                f"OpenRouter request failed with HTTP {exc.code}: {response_body[:500]}"
            ) from exc
        except error.URLError as exc:
            raise RecommendationProviderResponseError(
                f"OpenRouter request could not be completed: {exc.reason}"
            ) from exc

        try:
            with response:
                while True:
                    raw_line = response.readline()
                    if not raw_line:
                        break
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    if line.startswith(":"):
                        yield {"comment": line[1:].strip()}
                        continue
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        yield {"done": True}
                        break
                    try:
                        payload_chunk = json.loads(data_str)
                    except json.JSONDecodeError as exc:
                        raise RecommendationProviderResponseError(
                            "OpenRouter returned a non-JSON streaming chunk."
                        ) from exc
                    yield payload_chunk
        except error.URLError as exc:
            raise RecommendationProviderResponseError(
                f"OpenRouter streaming request could not be completed: {exc.reason}"
            ) from exc
        except OSError as exc:
            raise RecommendationProviderResponseError(
                f"OpenRouter streaming request failed while reading the response: {exc}"
            ) from exc

    def _extract_message_text(self, response_payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        choices = response_payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise RecommendationProviderResponseError("OpenRouter response did not include choices.")

        choice = choices[0]
        message = choice.get("message")
        if not isinstance(message, dict):
            raise RecommendationProviderResponseError("OpenRouter response did not include a valid message payload.")

        content = message.get("content")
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
        else:
            text = ""

        if not text.strip():
            raise RecommendationProviderResponseError("OpenRouter message content was empty.")
        return text, message

    def _parse_json_text(self, content: str) -> dict[str, Any]:
        raw = content.strip()
        if raw.startswith("```"):
            raw = raw.strip("`")
            if raw.startswith("json"):
                raw = raw[4:].lstrip()
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RecommendationProviderResponseError(
                "Model response was not valid JSON despite JSON mode."
            ) from exc
        if not isinstance(payload, dict):
            raise RecommendationProviderResponseError("Model response JSON must be an object.")
        return payload

    def _provider_metadata(self, response_payload: dict[str, Any], message: dict[str, Any]) -> ProviderMetadata:
        finish_reason = None
        if isinstance(response_payload.get("choices"), list) and response_payload["choices"]:
            finish_reason = response_payload["choices"][0].get("finish_reason")
        raw_status = finish_reason or "ok"
        if message.get("reasoning_details"):
            raw_status = f"{raw_status};reasoning_details_present"
        return ProviderMetadata(
            provider_name="openrouter",
            provider_mode=ProviderMode.LIVE_READY,
            model_name=self.config.openrouter_model,
            raw_status=raw_status,
        )

    def _build_evaluator_messages(self, evaluator_input: EvaluatorInput) -> list[dict[str, str]]:
        baseline = evaluator_input.baseline_recommendation
        return [
            {
                "role": "system",
                "content": (
                    "You are evaluating a deterministic B2B commercial recommendation. "
                    "You must return only valid JSON. "
                    "Do not invent benchmark facts. "
                    "Assess evidence alignment, pricing coherence, term-package coherence, negotiation-lever coherence, "
                    "explanation quality, guardrail compliance, and escalation appropriateness. "
                    "Return JSON with keys: disposition, should_optimize, overall_summary, findings, strengths, weaknesses, suggested_improvements. "
                    "Use disposition values only from: approve_baseline, optimize, escalate. "
                    "Each finding must include: category, score, assessment, summary."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "execution_mode": evaluator_input.execution_mode,
                        "baseline_recommendation": to_serializable(baseline),
                    },
                    sort_keys=True,
                ),
            },
        ]

    def _build_optimizer_messages(self, optimizer_input: OptimizerInput) -> list[dict[str, str]]:
        baseline = optimizer_input.baseline_recommendation
        return [
            {
                "role": "system",
                "content": (
                    "You are refining a deterministic B2B commercial recommendation. "
                    "You must return only valid JSON and must not change benchmark facts or break constraints. "
                    "You may improve recommendation framing, rationale, term-package coherence, and negotiation-lever presentation. "
                    "Return JSON with keys: summary and candidate. "
                    "Candidate must be either null or an object with keys: recommended_price, recommendation_strength, term_package, "
                    "negotiation_levers, rationale, caveats, escalation_required, approval_recommended, escalation_reasons, suggested_actions. "
                    "If you do not propose a candidate, return candidate as null."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "execution_mode": optimizer_input.execution_mode,
                        "baseline_recommendation": to_serializable(baseline),
                        "evaluator_output": to_serializable(optimizer_input.evaluator_output),
                    },
                    sort_keys=True,
                ),
            },
        ]

    def _evaluator_response_format(self) -> dict[str, Any]:
        return {
            "type": "json_schema",
            "json_schema": {
                "name": "pricing_evaluator_output",
                "strict": True,
                "schema": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "disposition": {
                            "type": "string",
                            "enum": ["approve_baseline", "optimize", "escalate"],
                        },
                        "should_optimize": {"type": "boolean"},
                        "overall_summary": {"type": "string"},
                        "findings": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "properties": {
                                    "category": {"type": "string"},
                                    "score": {"type": "number"},
                                    "assessment": {"type": "string"},
                                    "summary": {"type": "string"},
                                },
                                "required": ["category", "score", "assessment", "summary"],
                            },
                        },
                        "strengths": {"type": "array", "items": {"type": "string"}},
                        "weaknesses": {"type": "array", "items": {"type": "string"}},
                        "suggested_improvements": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": [
                        "disposition",
                        "should_optimize",
                        "overall_summary",
                        "findings",
                        "strengths",
                        "weaknesses",
                        "suggested_improvements",
                    ],
                },
            },
        }

    def _optimizer_response_format(self) -> dict[str, Any]:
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
            ],
        }
        return {
            "type": "json_schema",
            "json_schema": {
                "name": "pricing_optimizer_output",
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

    def _normalize_disposition(self, raw_value: str) -> EvaluatorDisposition:
        normalized = raw_value.strip().lower()
        if normalized in {"approve_baseline", "approved", "accept", "accept_baseline"}:
            return EvaluatorDisposition.APPROVE_BASELINE
        if normalized in {"optimize", "optimize_baseline", "accept_with_minor_refinements", "refine"}:
            return EvaluatorDisposition.OPTIMIZE
        if normalized in {"escalate", "requires_escalation"}:
            return EvaluatorDisposition.ESCALATE
        raise ValueError(f"Unsupported evaluator disposition: {raw_value}")

    def _parse_evaluator_output(self, payload: dict[str, Any], metadata: ProviderMetadata) -> EvaluatorOutput:
        try:
            disposition = self._normalize_disposition(str(payload["disposition"]))
            should_optimize = bool(payload["should_optimize"])
            findings = [
                EvaluationFinding(
                    category=str(item["category"]),
                    score=float(item["score"]),
                    assessment=str(item["assessment"]),
                    summary=str(item["summary"]),
                )
                for item in payload.get("findings", [])
            ]
            return EvaluatorOutput(
                disposition=disposition,
                should_optimize=should_optimize,
                overall_summary=str(payload["overall_summary"]),
                findings=findings,
                strengths=[str(item) for item in payload.get("strengths", [])],
                weaknesses=[str(item) for item in payload.get("weaknesses", [])],
                suggested_improvements=[str(item) for item in payload.get("suggested_improvements", [])],
                provider_metadata=metadata,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise RecommendationProviderResponseError(
                "Evaluator response could not be parsed into the expected contract."
            ) from exc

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

    def _parse_optimizer_output(self, payload: dict[str, Any], metadata: ProviderMetadata) -> OptimizerOutput:
        try:
            candidate_payload = payload.get("candidate")
            candidate = None
            if candidate_payload is not None:
                candidate = OptimizedRecommendationCandidate(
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
                )
            return OptimizerOutput(
                summary=str(payload["summary"]),
                candidate=candidate,
                provider_metadata=metadata,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise RecommendationProviderResponseError(
                "Optimizer response could not be parsed into the expected contract."
            ) from exc

    def evaluate(self, evaluator_input: EvaluatorInput) -> EvaluatorOutput | object:
        response_payload = self._request_chat_completion(
            self._build_evaluator_messages(evaluator_input),
            self._evaluator_response_format(),
        )
        content, message = self._extract_message_text(response_payload)
        metadata = self._provider_metadata(response_payload, message)
        parsed_payload = self._parse_json_text(content)
        return self._parse_evaluator_output(parsed_payload, metadata)

    def optimize(self, optimizer_input: OptimizerInput) -> OptimizerOutput | object:
        response_payload = self._request_chat_completion(
            self._build_optimizer_messages(optimizer_input),
            self._optimizer_response_format(),
        )
        content, message = self._extract_message_text(response_payload)
        metadata = self._provider_metadata(response_payload, message)
        parsed_payload = self._parse_json_text(content)
        return self._parse_optimizer_output(parsed_payload, metadata)
