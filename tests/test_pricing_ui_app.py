from __future__ import annotations

from fastapi.testclient import TestClient

from pricing_foundation.commercial_recommendation import CommercialRecommendationService
from pricing_foundation.evaluator_optimizer.config import LLMProviderConfig
from pricing_foundation.multi_hop_recommendation import MultiHopRecommendationService, MultiHopStreamEvent, MultiHopStreamEventType
from pricing_foundation.ui_app.main import app
from pricing_foundation.ui_app import routes
from pricing_foundation.pricing_agent import PricingAgentService
from pricing_foundation.pricing_agent.contracts import PricingAgentRouteSelection, PricingAgentRoutingDecision


client = TestClient(app)


def test_frontend_root_serves_app_shell() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "Pricing Foundation Manual Runner" in response.text
    assert "/static/app.js" in response.text


def test_examples_endpoint_returns_manual_test_payloads() -> None:
    response = client.get("/api/pricing-agent/examples")

    assert response.status_code == 200
    payload = response.json()
    assert payload["structured_examples"]
    assert payload["natural_language_examples"]


def test_structured_request_runs_through_pricing_agent() -> None:
    response = client.post(
        "/api/pricing-agent/run",
        json={
            "input_mode": "structured",
            "structured_request": {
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
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["result"]["routing_decision"]["decision"] == "direct_recommendation"
    assert payload["result"]["final_recommendation_mode"] == "direct_analog"
    assert payload["result"]["final_recommendation"] is not None


def test_structured_request_keeps_entered_term_fixed_in_final_package() -> None:
    response = client.post(
        "/api/pricing-agent/run",
        json={
            "input_mode": "structured",
            "structured_request": {
                "customer_segment": "smb",
                "region": "NA",
                "lifecycle_type": "net_new",
                "annual_transactions": 180000,
                "user_count": 85,
                "contract_length_months": 24,
                "product_bundle": "single_product",
                "support_tier": "standard",
                "implementation_complexity": "high",
                "competitor_present": False,
                "competitor_name": None,
                "product_family": "visibility",
            },
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert (
        payload["result"]["final_recommendation"]["term_recommendation"]["recommended_contract_length_months"]
        == 24
    )


def test_natural_language_request_returns_missing_information_conservatively() -> None:
    response = client.post(
        "/api/pricing-agent/run",
        json={
            "input_mode": "natural_language",
            "natural_language_request": "Need pricing for an enterprise renewal in EMEA.",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["result"]["routing_decision"]["decision"] == "insufficient_input"
    assert "scale_driver" in payload["result"]["missing_information"]["missing_required_fields"]


def test_invalid_request_shape_is_rejected_cleanly() -> None:
    response = client.post(
        "/api/pricing-agent/run",
        json={
            "input_mode": "structured",
        },
    )

    assert response.status_code == 422


def test_live_optimization_request_selects_live_evaluator_provider_when_configured(monkeypatch) -> None:
    marker = object()

    monkeypatch.setattr(
        routes,
        "load_llm_provider_config",
        lambda: LLMProviderConfig(
            openrouter_api_key="test-key",
            openrouter_base_url="https://openrouter.ai/api/v1",
            openrouter_model="z-ai/glm-5.1",
            llm_timeout_seconds=30.0,
            llm_max_retries=1,
        ),
    )
    monkeypatch.setattr(routes, "OpenRouterLiveReadyProvider", lambda config: marker)

    service = routes._build_pricing_agent_service(
        routes.PricingAgentRunRequest(
            input_mode="structured",
            structured_request={
                "customer_segment": "smb",
                "region": "NA",
                "lifecycle_type": "net_new",
                "annual_transactions": 180000,
                "user_count": 85,
                "contract_length_months": 12,
                "product_bundle": "single_product",
                "support_tier": "standard",
                "implementation_complexity": "low",
                "live_optimization_requested": True,
            },
        )
    )

    assert service.evaluator_optimizer_service.provider is marker


def test_creative_request_selects_live_multi_hop_provider_when_configured(monkeypatch) -> None:
    marker = object()

    monkeypatch.setattr(
        routes,
        "load_llm_provider_config",
        lambda: LLMProviderConfig(
            openrouter_api_key="test-key",
            openrouter_base_url="https://openrouter.ai/api/v1",
            openrouter_model="z-ai/glm-5.1",
            llm_timeout_seconds=30.0,
            llm_max_retries=1,
        ),
    )
    monkeypatch.setattr(routes, "OpenRouterMultiHopSynthesisProvider", lambda config: marker)

    service = routes._build_pricing_agent_service(
        routes.PricingAgentRunRequest(
            input_mode="structured",
            structured_request={
                "customer_segment": "smb",
                "region": "NA",
                "lifecycle_type": "net_new",
                "annual_transactions": 180000,
                "user_count": 85,
                "contract_length_months": 12,
                "product_bundle": "single_product",
                "support_tier": "standard",
                "implementation_complexity": "low",
                "creative_pricing_requested": True,
            },
        )
    )

    assert service.multi_hop_service.synthesis_provider is marker


def test_streaming_creative_request_returns_progress_and_final_event(monkeypatch) -> None:
    from tests.test_multi_hop_recommendation import StreamingStubProvider, make_candidate_callback

    def build_stubbed_service(_payload):
        commercial_service = CommercialRecommendationService()
        multi_hop_service = MultiHopRecommendationService(
            commercial_service=commercial_service,
            synthesis_provider=StreamingStubProvider(make_candidate_callback()),
            execution_mode="live_openrouter",
        )
        return PricingAgentService(
            commercial_service=commercial_service,
            multi_hop_service=multi_hop_service,
        )

    monkeypatch.setattr(routes, "_build_pricing_agent_service", build_stubbed_service)

    with client.stream(
        "POST",
        "/api/pricing-agent/run-stream",
        json={
            "input_mode": "structured",
            "structured_request": {
                "customer_segment": "smb",
                "region": "NA",
                "lifecycle_type": "net_new",
                "annual_transactions": 180000,
                "user_count": 85,
                "contract_length_months": 12,
                "product_bundle": "single_product",
                "support_tier": "standard",
                "implementation_complexity": "low",
                "creative_pricing_requested": True,
            },
        },
    ) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())

    assert "event: routing_decision" in body
    assert "event: provider_progress" in body
    assert "event: final_result" in body
    assert "\"multi_hop_recommendation\"" in body


def test_streaming_route_emits_terminal_result_if_provider_stream_ends_without_final(monkeypatch) -> None:
    class IncompleteStreamingMultiHopService(MultiHopRecommendationService):
        def stream_multi_hop_decision_ready_recommendation(self, _request):
            yield MultiHopStreamEvent(
                event_type=MultiHopStreamEventType.WORKFLOW_STARTED,
                stage="workflow",
                message="Starting multi-hop pricing workflow.",
                payload=None,
            )
            yield MultiHopStreamEvent(
                event_type=MultiHopStreamEventType.PROVIDER_PROGRESS,
                stage="provider",
                message="Provider is still processing.",
                payload=None,
            )

    def build_stubbed_service(_payload):
        commercial_service = CommercialRecommendationService()
        service = PricingAgentService(
            commercial_service=commercial_service,
            multi_hop_service=IncompleteStreamingMultiHopService(commercial_service=commercial_service),
        )

        def determine_execution_path(normalized_request, baseline_recommendation):
            return (
                PricingAgentRouteSelection(
                    decision=PricingAgentRoutingDecision.MULTI_HOP_RECOMMENDATION,
                    reasons=["Creative or explicit multi-hop pricing was requested, so bounded multi-hop evidence mode was selected."],
                    used_multi_hop=True,
                    exploratory=True,
                ),
                None,
            )

        service.determine_execution_path = determine_execution_path
        return service

    monkeypatch.setattr(routes, "_build_pricing_agent_service", build_stubbed_service)

    with client.stream(
        "POST",
        "/api/pricing-agent/run-stream",
        json={
            "input_mode": "structured",
            "structured_request": {
                "customer_segment": "smb",
                "region": "NA",
                "lifecycle_type": "net_new",
                "annual_transactions": 180000,
                "user_count": 85,
                "contract_length_months": 12,
                "product_bundle": "single_product",
                "support_tier": "standard",
                "implementation_complexity": "low",
                "creative_pricing_requested": True,
            },
        },
    ) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())

    assert "event: final_result" in body
    assert "Live multi-hop stream ended before a final result was produced" in body
