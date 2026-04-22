from __future__ import annotations

from pathlib import Path
import json

from fastapi import APIRouter
from fastapi.responses import FileResponse, StreamingResponse

from pricing_foundation.commercial_recommendation import CommercialRecommendationService
from pricing_foundation.evaluator_optimizer import (
    OpenRouterLiveReadyProvider,
    RecommendationEvaluatorOptimizerService,
    load_llm_provider_config,
)
from pricing_foundation.multi_hop_recommendation import (
    MultiHopRecommendationRequest,
    MultiHopRecommendationService,
    MultiHopStreamEvent,
    MultiHopStreamEventType,
    OpenRouterMultiHopSynthesisProvider,
)
from pricing_foundation.pricing_agent import PricingAgentService, summarize_pricing_agent_result
from pricing_foundation.pricing_agent.contracts import PricingAgentRoutingDecision
from pricing_foundation.pricing_agent.parser import parse_natural_language_request
from pricing_foundation.pricing_engine import to_serializable

from .schemas import PricingAgentExamplesResponse, PricingAgentRunRequest, PricingAgentRunResponse

router = APIRouter()

ASSETS_DIR = Path(__file__).resolve().parent / "static"

STRUCTURED_EXAMPLES = [
    {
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
    {
        "customer_segment": "enterprise",
        "region": "NA",
        "lifecycle_type": "renewal",
        "annual_transactions": 8500000,
        "user_count": 3200,
        "contract_length_months": 36,
        "product_bundle": "bundle",
        "support_tier": "enterprise",
        "implementation_complexity": "high",
        "competitor_present": True,
        "competitor_name": "tradeflow",
        "product_family": "compliance",
        "creative_pricing_requested": True,
    },
]

NATURAL_LANGUAGE_EXAMPLES = [
    "Need pricing for an SMB net new NA visibility deal with 180k annual transactions, 85 users, a 12-month single-product contract, standard support, and low implementation complexity.",
    "Need creative pricing for an enterprise renewal in NA with 8.5M annual transactions, 3200 users, a 36-month bundled compliance contract, enterprise support, high implementation complexity, and a known competitor named TradeFlow.",
    "Need pricing for an enterprise renewal in EMEA.",
]


def _normalize_structured_ui_request(structured_request: dict[str, object]) -> dict[str, object]:
    payload = dict(structured_request)
    contract_length = payload.get("contract_length_months")
    if contract_length is None:
        return payload

    raw_constraints = payload.get("constraints")
    constraints = dict(raw_constraints) if isinstance(raw_constraints, dict) else {}
    if constraints.get("fixed_term_months") is None:
        constraints["fixed_term_months"] = contract_length
    payload["constraints"] = constraints
    return payload


def _requests_live_optimization(payload: PricingAgentRunRequest) -> bool:
    if payload.input_mode == "structured":
        return bool(payload.structured_request and payload.structured_request.get("live_optimization_requested"))
    if not payload.natural_language_request:
        return False
    parsed_fields, _ = parse_natural_language_request(payload.natural_language_request)
    return bool(parsed_fields.get("live_optimization_requested", False))


def _requests_live_multi_hop(payload: PricingAgentRunRequest) -> bool:
    if payload.input_mode == "structured":
        structured_request = payload.structured_request or {}
        return bool(
            structured_request.get("creative_pricing_requested")
            or structured_request.get("multi_hop_override_requested")
        )
    if not payload.natural_language_request:
        return False
    parsed_fields, _ = parse_natural_language_request(payload.natural_language_request)
    return bool(
        parsed_fields.get("creative_pricing_requested", False)
        or parsed_fields.get("multi_hop_override_requested", False)
    )


def _build_pricing_agent_service(payload: PricingAgentRunRequest) -> PricingAgentService:
    commercial_service = CommercialRecommendationService()
    config = load_llm_provider_config()

    evaluator_service = RecommendationEvaluatorOptimizerService(commercial_service=commercial_service)
    if config.has_api_key and _requests_live_optimization(payload):
        evaluator_service = RecommendationEvaluatorOptimizerService(
            commercial_service=commercial_service,
            provider=OpenRouterLiveReadyProvider(config),
            execution_mode="live_openrouter",
        )

    multi_hop_service = MultiHopRecommendationService(commercial_service=commercial_service)
    if config.has_api_key and _requests_live_multi_hop(payload):
        multi_hop_service = MultiHopRecommendationService(
            commercial_service=commercial_service,
            synthesis_provider=OpenRouterMultiHopSynthesisProvider(config),
            execution_mode="live_openrouter",
        )

    return PricingAgentService(
        commercial_service=commercial_service,
        evaluator_optimizer_service=evaluator_service,
        multi_hop_service=multi_hop_service,
    )


def _sse_message(event_name: str, payload: dict[str, object]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"


def _single_result_stream(result, summary: str):
    yield _sse_message(
        "final_result",
        {
            "event_type": MultiHopStreamEventType.FINAL_RESULT.value,
            "stage": "final",
            "message": "Pricing workflow completed.",
            "payload": {
                "result": to_serializable(result),
                "summary": summary,
            },
        },
    )


@router.get("/", include_in_schema=False)
def pricing_agent_frontend() -> FileResponse:
    return FileResponse(ASSETS_DIR / "index.html")


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/api/pricing-agent/examples", response_model=PricingAgentExamplesResponse)
def pricing_agent_examples() -> PricingAgentExamplesResponse:
    return PricingAgentExamplesResponse(
        structured_examples=STRUCTURED_EXAMPLES,
        natural_language_examples=NATURAL_LANGUAGE_EXAMPLES,
    )


@router.post("/api/pricing-agent/run", response_model=PricingAgentRunResponse)
def run_pricing_agent(payload: PricingAgentRunRequest) -> PricingAgentRunResponse:
    service = _build_pricing_agent_service(payload)
    raw_request = (
        _normalize_structured_ui_request(payload.structured_request)
        if payload.input_mode == "structured" and payload.structured_request is not None
        else payload.natural_language_request
    )
    result = service.run_pricing_agent(raw_request)
    return PricingAgentRunResponse(
        result=to_serializable(result),
        summary=summarize_pricing_agent_result(result),
    )


@router.post("/api/pricing-agent/run-stream")
def run_pricing_agent_stream(payload: PricingAgentRunRequest) -> StreamingResponse:
    service = _build_pricing_agent_service(payload)
    raw_request = (
        _normalize_structured_ui_request(payload.structured_request)
        if payload.input_mode == "structured" and payload.structured_request is not None
        else payload.natural_language_request
    )

    def event_stream():
        normalized_request = service.parse_and_normalize_request(raw_request)
        missing_information = service.handle_missing_information(normalized_request)
        if missing_information is not None or normalized_request.commercial_request is None:
            result = service.run_pricing_agent(raw_request)
            yield from _single_result_stream(result, summarize_pricing_agent_result(result))
            return

        baseline = service.commercial_service.generate_decision_ready_recommendation(normalized_request.commercial_request)
        route_selection, multi_hop_suggestion = service.determine_execution_path(normalized_request, baseline)
        yield _sse_message(
            "routing_decision",
            {
                "event_type": "routing_decision",
                "stage": "routing",
                "message": "Pricing agent selected an execution path.",
                "payload": {
                    "decision": route_selection.decision.value,
                    "reasons": route_selection.reasons,
                    "used_multi_hop": route_selection.used_multi_hop,
                    "used_live_optimization": route_selection.used_live_optimization,
                },
            },
        )

        if route_selection.decision != PricingAgentRoutingDecision.MULTI_HOP_RECOMMENDATION:
            result = service.run_pricing_agent(raw_request)
            payload_body = {
                "result": to_serializable(result),
                "summary": summarize_pricing_agent_result(result),
            }
            if multi_hop_suggestion is not None:
                payload_body["multi_hop_suggestion"] = to_serializable(multi_hop_suggestion)
            yield _sse_message(
                "final_result",
                {
                    "event_type": MultiHopStreamEventType.FINAL_RESULT.value,
                    "stage": "final",
                    "message": "Pricing workflow completed without live multi-hop streaming.",
                    "payload": payload_body,
                },
            )
            return

        multi_hop_request = MultiHopRecommendationRequest(
            commercial_request=normalized_request.commercial_request,
            creative_pricing_requested=normalized_request.creative_pricing_requested,
            multi_hop_override_requested=normalized_request.multi_hop_override_requested,
            exploration_notes=normalized_request.exploration_notes,
        )
        final_event_emitted = False
        try:
            for event in service.multi_hop_service.stream_multi_hop_decision_ready_recommendation(multi_hop_request):
                if isinstance(event, MultiHopStreamEvent) and event.event_type == MultiHopStreamEventType.FINAL_RESULT:
                    final_event_emitted = True
                    multi_hop_result = (event.payload or {}).get("multi_hop_result")
                    trace_notes = [
                        "Module 6 produced the baseline recommendation.",
                        "Module 8 completed a bounded multi-hop streaming run.",
                    ]
                    outcome = getattr(multi_hop_result, "outcome", None)
                    outcome_value = getattr(outcome, "value", outcome)
                    if multi_hop_result is not None and outcome_value != "synthesized_accepted":
                        trace_notes.append("The live multi-hop path did not yield an accepted synthesized result, so the baseline recommendation was preserved.")
                    agent_result = service._build_result(
                        normalized_request=normalized_request,
                        route_selection=route_selection,
                        missing_information=None,
                        baseline_recommendation=baseline,
                        multi_hop_result=multi_hop_result,
                        final_recommendation=multi_hop_result.final_recommendation if multi_hop_result is not None else baseline,
                        trace_notes=trace_notes,
                    )
                    payload_body = {
                        "event_type": event.event_type.value,
                        "stage": event.stage,
                        "message": event.message,
                        "payload": {
                            "result": to_serializable(agent_result),
                            "summary": summarize_pricing_agent_result(agent_result),
                        },
                    }
                else:
                    payload_body = to_serializable(event)
                yield _sse_message(payload_body["event_type"], payload_body)
        except Exception as exc:
            yield _sse_message(
                "workflow_failed",
                {
                    "event_type": MultiHopStreamEventType.WORKFLOW_FAILED.value,
                    "stage": "fallback",
                    "message": "Live multi-hop streaming failed unexpectedly; preserving baseline recommendation.",
                    "payload": {"reason": str(exc)},
                },
            )
        if not final_event_emitted:
            agent_result = service._build_result(
                normalized_request=normalized_request,
                route_selection=route_selection,
                missing_information=None,
                baseline_recommendation=baseline,
                final_recommendation=baseline,
                trace_notes=[
                    "Module 6 produced the baseline recommendation.",
                    "Live multi-hop streaming did not produce a terminal result, so the baseline recommendation was preserved.",
                ],
            )
            yield _sse_message(
                "final_result",
                {
                    "event_type": MultiHopStreamEventType.FINAL_RESULT.value,
                    "stage": "final",
                    "message": "Live multi-hop stream ended before a final result was produced; baseline recommendation preserved.",
                    "payload": {
                        "result": to_serializable(agent_result),
                        "summary": summarize_pricing_agent_result(agent_result),
                    },
                },
            )

    return StreamingResponse(event_stream(), media_type="text/event-stream")
