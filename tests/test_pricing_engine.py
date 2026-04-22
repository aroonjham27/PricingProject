from __future__ import annotations

from pathlib import Path

from pricing_foundation.pricing_engine import (
    EmbeddingProviderError,
    HybridEmbeddingComparableRetriever,
    PricingRecommendationService,
    PRICE_BAND_NEIGHBORHOOD_SIZE,
    RecommendationStatus,
    SCENARIO_FIXTURES,
    HuggingFaceFeatureExtractionEmbeddingProvider,
    LocalHashEmbeddingProvider,
    build_default_comparable_retriever,
    to_serializable,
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


def build_service() -> PricingRecommendationService:
    return PricingRecommendationService(
        comparable_retriever=HybridEmbeddingComparableRetriever(LocalHashEmbeddingProvider())
    )


def test_pricing_recommendation_is_deterministic():
    service = build_service()
    request = SCENARIO_FIXTURES["mid_market_net_new_competitor"]

    first = to_serializable(service.generate_pricing_recommendation(request))
    second = to_serializable(service.generate_pricing_recommendation(request))

    assert first == second


def test_comparable_deals_are_ranked_and_hard_filter_aware():
    service = build_service()
    request = SCENARIO_FIXTURES["smb_net_new_low_complexity"]

    result = service.get_comparable_deals(request)

    assert result.status == RecommendationStatus.OK
    assert len(result.comparable_deals) >= 8
    assert result.comparable_deals[0].match_score >= result.comparable_deals[-1].match_score
    top_deals = result.comparable_deals[:5]
    assert all(deal.sales_region.lower() == request.region.value.lower() for deal in top_deals)
    assert all((deal.primary_product_family or "").lower() == (request.product_family or "").lower() for deal in top_deals)


def test_default_retriever_uses_local_hash_provider_without_hf_token(monkeypatch):
    monkeypatch.delenv("HUGGINGFACE_API_KEY", raising=False)
    monkeypatch.delenv("HF_TOKEN", raising=False)

    retriever = build_default_comparable_retriever(env_path=Path.cwd() / "tests" / ".missing-hf.env")

    assert retriever.embedding_provider.provider_name == "local_hash_embedding"


def test_huggingface_embedding_provider_uses_router_endpoint():
    class _CapturingClient:
        def __init__(self) -> None:
            self.payload = None
            self.model = None
            self.normalize = None
            self.truncate = None

        def feature_extraction(self, text, *, model=None, normalize=None, truncate=None, **kwargs):
            self.payload = text
            self.model = model
            self.normalize = normalize
            self.truncate = truncate
            return [[1.0, 0.0], [0.0, 1.0]]

    client = _CapturingClient()
    provider = HuggingFaceFeatureExtractionEmbeddingProvider(api_key="hf_test", client=client)

    vectors = provider.embed_texts(["query text", "candidate text"])

    assert client.model == "BAAI/bge-m3"
    assert client.payload == ["query text", "candidate text"]
    assert client.normalize is True
    assert client.truncate is True
    assert len(vectors) == 2
    assert vectors[0] == [1.0, 0.0]


def test_huggingface_embedding_provider_surfaces_permission_guidance_on_403():
    class _ForbiddenClient:
        def feature_extraction(self, text, *, model=None, normalize=None, truncate=None, **kwargs):
            raise RuntimeError("403 Forbidden: This authentication method does not have sufficient permissions to call Inference Providers")

    provider = HuggingFaceFeatureExtractionEmbeddingProvider(api_key="hf_test", client=_ForbiddenClient())

    try:
        provider.embed_texts(["query text"])
        assert False, "Expected EmbeddingProviderError"
    except EmbeddingProviderError as exc:
        assert "Inference Providers permission" in str(exc)


def test_huggingface_embedding_provider_falls_back_from_sentence_similarity_model():
    class _FallbackClient:
        def __init__(self) -> None:
            self.models: list[str] = []

        def feature_extraction(self, text, *, model=None, normalize=None, truncate=None, **kwargs):
            self.models.append(model)
            if model == "BAAI/bge-m3":
                raise RuntimeError("400 Bad Request: SentenceSimilarityPipeline.__call__() missing 1 required positional argument: 'sentences'")
            return [[1.0, 0.0]]

    client = _FallbackClient()
    provider = HuggingFaceFeatureExtractionEmbeddingProvider(api_key="hf_test", client=client)

    vectors = provider.embed_texts(["query text"])

    assert client.models == ["BAAI/bge-m3", "intfloat/multilingual-e5-large"]
    assert provider.provider_name == "huggingface:intfloat/multilingual-e5-large"
    assert vectors == [[1.0, 0.0]]


def test_huggingface_embedding_provider_splits_batches_on_transient_connection_reset():
    class _SplitBatchClient:
        def __init__(self) -> None:
            self.batch_sizes: list[int] = []

        def feature_extraction(self, text, *, model=None, normalize=None, truncate=None, **kwargs):
            self.batch_sizes.append(len(text))
            if len(text) > 1:
                raise RuntimeError("[WinError 10054] An existing connection was forcibly closed by the remote host")
            return [[1.0, 0.0] for _ in text]

    client = _SplitBatchClient()
    provider = HuggingFaceFeatureExtractionEmbeddingProvider(api_key="hf_test", client=client)

    vectors = provider.embed_texts(["a", "b", "c", "d"])

    assert client.batch_sizes[0] == 4
    assert client.batch_sizes.count(1) == 4
    assert len(vectors) == 4


def test_retriever_falls_back_to_local_hash_when_huggingface_transport_drops():
    class _FlakyProvider:
        @property
        def provider_name(self) -> str:
            return "huggingface:BAAI/bge-m3"

        def embed_texts(self, texts):
            raise EmbeddingProviderError("Hugging Face embedding request failed: [WinError 10054] An existing connection was forcibly closed by the remote host")

    request = SCENARIO_FIXTURES["smb_net_new_low_complexity"]
    repository_service = build_service()
    retriever = HybridEmbeddingComparableRetriever(
        embedding_provider=_FlakyProvider(),
        fallback_embedding_provider=LocalHashEmbeddingProvider(),
    )

    scored, _, _, applied_filters = retriever.select_scored_comparables(
        request=request,
        records=repository_service._pricing_records,
        require_benchmark_ready=True,
    )

    assert len(scored) >= 8
    assert "huggingface embedding request failed transiently; fell back to local hash embedding" in applied_filters
    assert "embedding nearest-neighbor ranking via local_hash_embedding" in applied_filters


def test_price_bands_are_positive_and_ordered():
    service = build_service()
    request = SCENARIO_FIXTURES["smb_net_new_low_complexity"]

    result = service.compute_price_bands(request)

    assert result.status == RecommendationStatus.OK
    assert result.floor is not None and result.target is not None and result.ceiling is not None
    assert result.floor.total_contract_value > 0
    assert result.floor.total_contract_value <= result.target.total_contract_value <= result.ceiling.total_contract_value
    assert result.floor.annualized_value <= result.target.annualized_value <= result.ceiling.annualized_value


def test_price_bands_use_top_50_scored_comparables():
    service = build_service()
    request = SCENARIO_FIXTURES["smb_net_new_low_complexity"]

    scored, _, _, _ = service.comparable_retriever.select_scored_comparables(
        request=request,
        records=service._pricing_records,
        require_benchmark_ready=True,
    )
    result = service.compute_price_bands(request)

    assert len(scored) > PRICE_BAND_NEIGHBORHOOD_SIZE
    assert result.comparable_count == PRICE_BAND_NEIGHBORHOOD_SIZE
    assert len(service.get_comparable_deals(request).comparable_deals) == request.requested_comparable_count


def test_scale_increase_moves_target_upward():
    service = build_service()
    base_request = SCENARIO_FIXTURES["smb_net_new_low_complexity"]
    larger_request = PricingRecommendationRequest(
        customer_segment=base_request.customer_segment,
        region=base_request.region,
        lifecycle_type=base_request.lifecycle_type,
        contract_length_months=base_request.contract_length_months,
        product_bundle=base_request.product_bundle,
        support_tier=base_request.support_tier,
        implementation_complexity=base_request.implementation_complexity,
        annual_transactions=base_request.annual_transactions * 3 if base_request.annual_transactions else None,
        user_count=base_request.user_count * 2 if base_request.user_count else None,
        competitor_present=base_request.competitor_present,
        competitor_name=base_request.competitor_name,
        product_family=base_request.product_family,
    )

    base_result = service.compute_price_bands(base_request)
    larger_result = service.compute_price_bands(larger_request)

    assert base_result.status == RecommendationStatus.OK
    assert larger_result.status == RecommendationStatus.OK
    assert larger_result.target.total_contract_value > base_result.target.total_contract_value


def test_lifecycle_patterns_emerge_in_win_rate_association():
    service = build_service()
    net_new_request = SCENARIO_FIXTURES["mid_market_net_new_competitor"]
    renewal_request = PricingRecommendationRequest(
        customer_segment=CustomerSegment.MID_MARKET,
        region=SalesRegion.EMEA,
        lifecycle_type=LifecycleType.RENEWAL,
        contract_length_months=24,
        product_bundle=ProductBundle.SINGLE_PRODUCT,
        support_tier=SupportTier.PREMIUM,
        implementation_complexity=ImplementationComplexity.MEDIUM,
        annual_transactions=1200000,
        user_count=450,
        competitor_present=True,
        competitor_name="GlobalFlow",
        product_family="visibility",
    )

    net_new_result = service.analyze_win_rate_sensitivity(net_new_request)
    renewal_result = service.analyze_win_rate_sensitivity(renewal_request)

    assert net_new_result.status == RecommendationStatus.OK
    assert renewal_result.status == RecommendationStatus.OK
    assert renewal_result.baseline_win_rate > net_new_result.baseline_win_rate


def test_term_summary_is_structured_for_strong_cohorts():
    service = build_service()
    request = SCENARIO_FIXTURES["enterprise_renewal_multi_year"]

    result = service.summarize_contract_term_benchmarks(request)

    assert result.status == RecommendationStatus.OK
    assert result.comparable_contract_count >= 5
    assert len(result.common_contract_lengths) > 0
    assert len(result.common_support_tiers) > 0
    assert result.implementation_fee_target is not None


def test_partial_optional_input_still_returns_recommendation():
    service = build_service()
    request = SCENARIO_FIXTURES["partial_optional_missing"]

    result = service.generate_pricing_recommendation(request)

    assert result.status in {RecommendationStatus.OK, RecommendationStatus.INSUFFICIENT_BENCHMARKS}
    assert result.reliability.score > 0
    assert len(result.key_influences) > 0 or result.insufficiency_reasons


def test_insufficient_input_returns_structured_result():
    service = build_service()
    request = SCENARIO_FIXTURES["insufficient_missing_scale"]

    result = service.generate_pricing_recommendation(request)

    assert result.status == RecommendationStatus.INSUFFICIENT_INPUT
    assert result.price_bands_result.target is None
    assert any("scale driver" in reason.lower() for reason in result.insufficiency_reasons)


def test_response_contract_is_tool_ready_and_serializable():
    service = build_service()
    request = SCENARIO_FIXTURES["expansion_bundle_medium_complexity"]

    result = service.generate_pricing_recommendation(request)
    payload = to_serializable(result)

    assert payload["status"] in {
        RecommendationStatus.OK.value,
        RecommendationStatus.INSUFFICIENT_BENCHMARKS.value,
    }
    assert "price_bands_result" in payload
    assert "comparable_deals_result" in payload
    assert "reliability" in payload
