from __future__ import annotations

import hashlib
import math
import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from huggingface_hub import InferenceClient

from .contracts import PricingRecommendationRequest
from .logic import MIN_PRICE_COMPARABLES, ScoredComparable, normalized_text, score_candidate
from .repository import PricingInputRecord

DEFAULT_HUGGINGFACE_BASE_URL = "https://router.huggingface.co/hf-inference/models"
DEFAULT_HUGGINGFACE_MODEL = "BAAI/bge-m3"
DEFAULT_HUGGINGFACE_FALLBACK_MODEL = "intfloat/multilingual-e5-large"
DEFAULT_HUGGINGFACE_BATCH_SIZE = 8
DEFAULT_HUGGINGFACE_MAX_RETRIES = 2


@dataclass(frozen=True)
class EmbeddingRetrieverConfig:
    provider: str
    huggingface_api_key: str | None
    huggingface_base_url: str
    huggingface_model: str
    timeout_seconds: float
    local_hash_dimensions: int


class EmbeddingProviderError(RuntimeError):
    pass


def parse_env_file(env_path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not env_path.exists():
        return values

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("'").strip('"')
    return values


def load_embedding_retriever_config(env_path: Path | None = None) -> EmbeddingRetrieverConfig:
    resolved_env_path = env_path if env_path is not None else Path.cwd() / ".env"
    file_values = parse_env_file(resolved_env_path)

    def read_value(key: str, default: str | None = None) -> str | None:
        return os.getenv(key, file_values.get(key, default))

    provider = (read_value("COMPARABLE_RETRIEVAL_PROVIDER", "auto") or "auto").strip().lower()
    timeout_raw = read_value("EMBEDDING_TIMEOUT_SECONDS", "30")
    hash_dimensions_raw = read_value("LOCAL_HASH_EMBEDDING_DIMENSIONS", "256")
    return EmbeddingRetrieverConfig(
        provider=provider,
        huggingface_api_key=read_value("HUGGINGFACE_API_KEY") or read_value("HF_TOKEN"),
        huggingface_base_url=read_value("HUGGINGFACE_EMBEDDING_BASE_URL", DEFAULT_HUGGINGFACE_BASE_URL)
        or DEFAULT_HUGGINGFACE_BASE_URL,
        huggingface_model=read_value("HUGGINGFACE_EMBEDDING_MODEL", DEFAULT_HUGGINGFACE_MODEL) or DEFAULT_HUGGINGFACE_MODEL,
        timeout_seconds=float(timeout_raw) if timeout_raw is not None else 30.0,
        local_hash_dimensions=max(64, int(hash_dimensions_raw) if hash_dimensions_raw is not None else 256),
    )


class DealEmbeddingProvider(ABC):
    @property
    @abstractmethod
    def provider_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


class LocalHashEmbeddingProvider(DealEmbeddingProvider):
    def __init__(self, dimensions: int = 256) -> None:
        self._dimensions = max(64, dimensions)

    @property
    def provider_name(self) -> str:
        return "local_hash_embedding"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_single(text) for text in texts]

    def _embed_single(self, text: str) -> list[float]:
        vector = [0.0] * self._dimensions
        for token in _tokenize(text):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            bucket = int.from_bytes(digest[:4], "big") % self._dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[bucket] += sign
        return _normalize_vector(vector)


class HuggingFaceFeatureExtractionEmbeddingProvider(DealEmbeddingProvider):
    def __init__(
        self,
        api_key: str,
        model_name: str = DEFAULT_HUGGINGFACE_MODEL,
        base_url: str = DEFAULT_HUGGINGFACE_BASE_URL,
        timeout_seconds: float = 30.0,
        client: InferenceClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._model_name = model_name
        self._active_model_name = model_name
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._client = client or InferenceClient(
            provider="hf-inference",
            api_key=api_key,
            timeout=timeout_seconds,
            base_url=base_url,
        )
        self._cache: dict[str, list[float]] = {}

    @property
    def provider_name(self) -> str:
        return f"huggingface:{self._active_model_name}"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        vectors_by_text: dict[str, list[float]] = {text: self._cache[text] for text in texts if text in self._cache}
        missing = [text for text in texts if text not in vectors_by_text]

        for chunk_start in range(0, len(missing), DEFAULT_HUGGINGFACE_BATCH_SIZE):
            chunk = missing[chunk_start : chunk_start + DEFAULT_HUGGINGFACE_BATCH_SIZE]
            try:
                chunk_vectors = self._embed_with_model(self._model_name, chunk)
                self._active_model_name = self._model_name
            except EmbeddingProviderError as exc:
                if self._should_retry_with_fallback(exc) and self._model_name != DEFAULT_HUGGINGFACE_FALLBACK_MODEL:
                    chunk_vectors = self._embed_with_model(DEFAULT_HUGGINGFACE_FALLBACK_MODEL, chunk)
                    self._active_model_name = DEFAULT_HUGGINGFACE_FALLBACK_MODEL
                else:
                    raise

            for text, vector in zip(chunk, chunk_vectors, strict=False):
                self._cache[text] = vector
                vectors_by_text[text] = vector

        return [vectors_by_text[text] for text in texts]

    def _embed_with_model(self, model_name: str, texts: list[str]) -> list[list[float]]:
        if len(texts) > 1:
            try:
                return self._embed_batch_with_model(model_name, texts)
            except EmbeddingProviderError as exc:
                if self._should_split_batch(exc):
                    midpoint = len(texts) // 2
                    left = self._embed_with_model(model_name, texts[:midpoint])
                    right = self._embed_with_model(model_name, texts[midpoint:])
                    return left + right
                raise
        return self._embed_batch_with_model(model_name, texts)

    def _embed_batch_with_model(self, model_name: str, texts: list[str]) -> list[list[float]]:
        last_error: EmbeddingProviderError | None = None
        for attempt in range(DEFAULT_HUGGINGFACE_MAX_RETRIES + 1):
            try:
                raw = self._client.feature_extraction(
                    texts,  # type: ignore[arg-type]
                    model=model_name,
                    normalize=True,
                    truncate=True,
                )
                vectors = _coerce_embedding_payload(raw.tolist() if hasattr(raw, "tolist") else raw)
                if len(vectors) != len(texts):
                    raise EmbeddingProviderError(
                        f"Hugging Face embedding response size mismatch: expected {len(texts)} vectors, got {len(vectors)}."
                    )
                return vectors
            except Exception as exc:
                message = str(exc)
                if "Inference Providers" in message and "permission" in message:
                    raise EmbeddingProviderError(
                        "Hugging Face embedding request failed with HTTP 403: "
                        "the configured token does not have Hugging Face Inference Providers permission."
                    ) from exc
                if "400" in message or "403" in message or "404" in message:
                    raise EmbeddingProviderError(f"Hugging Face embedding request failed: {message}") from exc
                last_error = EmbeddingProviderError(f"Hugging Face embedding request failed: {message}")

            if attempt >= DEFAULT_HUGGINGFACE_MAX_RETRIES:
                assert last_error is not None
                raise last_error
            time.sleep(0.5 * (attempt + 1))
        raise EmbeddingProviderError("Hugging Face embedding request failed unexpectedly.")

    def _should_retry_with_fallback(self, exc: EmbeddingProviderError) -> bool:
        message = str(exc)
        return "SentenceSimilarityPipeline.__call__() missing 1 required positional argument: 'sentences'" in message

    def _should_split_batch(self, exc: EmbeddingProviderError) -> bool:
        message = str(exc)
        return "forcibly closed by the remote host" in message or "Connection reset by peer" in message


class ComparableRetriever(ABC):
    @abstractmethod
    def select_scored_comparables(
        self,
        request: PricingRecommendationRequest,
        records: list[PricingInputRecord],
        require_benchmark_ready: bool,
    ) -> tuple[list[ScoredComparable], int, int, list[str]]:
        raise NotImplementedError


class HybridEmbeddingComparableRetriever(ComparableRetriever):
    def __init__(
        self,
        embedding_provider: DealEmbeddingProvider,
        fallback_embedding_provider: DealEmbeddingProvider | None = None,
    ) -> None:
        self.embedding_provider = embedding_provider
        self.fallback_embedding_provider = fallback_embedding_provider

    def select_scored_comparables(
        self,
        request: PricingRecommendationRequest,
        records: list[PricingInputRecord],
        require_benchmark_ready: bool,
    ) -> tuple[list[ScoredComparable], int, int, list[str]]:
        if require_benchmark_ready:
            pool = [
                record
                for record in records
                if record.pricing_benchmark_ready_flag
                and record.outcome == "won"
                and record.total_contract_value is not None
                and record.annualized_contract_value is not None
            ]
        else:
            pool = [
                record
                for record in records
                if record.mature_pricing_flag
                and record.total_contract_value is not None
                and record.annualized_contract_value is not None
            ]

        exact_lifecycle_pool = [record for record in pool if record.customer_lifecycle_type == request.lifecycle_type.value]
        applied_filters = ["semantic.vw_pricing_inputs", "non-null total_contract_value", "non-null annualized_contract_value"]
        applied_filters.append("won benchmark-ready deals" if require_benchmark_ready else "mature-pricing deals across wins and losses")

        filtered_pool, hard_filter_notes = _apply_hard_filters(request, pool)
        applied_filters.extend(hard_filter_notes)

        request_text = _build_request_embedding_text(request)
        record_texts = [_build_record_embedding_text(record) for record in filtered_pool]
        active_provider = self.embedding_provider
        try:
            query_vector = active_provider.embed_texts([request_text])[0]
            candidate_vectors = active_provider.embed_texts(record_texts)
        except EmbeddingProviderError as exc:
            if not self._should_fallback_to_local_hash(exc):
                raise
            if self.fallback_embedding_provider is None:
                raise
            active_provider = self.fallback_embedding_provider
            applied_filters.append("huggingface embedding request failed transiently; fell back to local hash embedding")
            query_vector = active_provider.embed_texts([request_text])[0]
            candidate_vectors = active_provider.embed_texts(record_texts)
        applied_filters.append(f"embedding nearest-neighbor ranking via {active_provider.provider_name}")

        aligned_scores: dict[int, float] = {}
        scored: list[ScoredComparable] = []
        for record, vector in zip(filtered_pool, candidate_vectors, strict=False):
            alignment = score_candidate(request, record)
            aligned_scores[record.opportunity_id] = alignment.score
            embedding_score = max(0.0, _cosine_similarity(query_vector, vector)) * 100.0
            scored.append(
                ScoredComparable(
                    record=record,
                    score=round(_blend_similarity_scores(embedding_score, alignment.score), 4),
                    matched_on=alignment.matched_on,
                    exact_lifecycle=alignment.exact_lifecycle,
                    exact_bundle=alignment.exact_bundle,
                )
            )

        scored.sort(
            key=lambda item: (
                -item.score,
                -aligned_scores.get(item.record.opportunity_id, 0.0),
                0 if item.exact_lifecycle else 1,
                0 if item.exact_bundle else 1,
                abs((item.record.term_months or request.contract_length_months) - request.contract_length_months),
                item.record.opportunity_id,
            )
        )

        threshold = 45.0
        filtered = [item for item in scored if item.score >= threshold]
        if len(filtered) < MIN_PRICE_COMPARABLES:
            threshold = 35.0
            filtered = [item for item in scored if item.score >= threshold]
            applied_filters.append("embedding score threshold relaxed to 35 due to thin comparable set")
        else:
            applied_filters.append("embedding score threshold 45")
        return filtered, len(exact_lifecycle_pool), len(pool), applied_filters

    def _should_fallback_to_local_hash(self, exc: EmbeddingProviderError) -> bool:
        message = str(exc).lower()
        return any(
            pattern in message
            for pattern in (
                "forcibly closed by the remote host",
                "connection reset by peer",
                "timed out",
                "timeout",
                "temporarily unavailable",
                "temporary failure",
                "connection aborted",
                "connection refused",
            )
        )


def build_default_comparable_retriever(env_path: Path | None = None) -> ComparableRetriever:
    config = load_embedding_retriever_config(env_path=env_path)
    provider = config.provider
    if provider == "huggingface":
        if not config.huggingface_api_key:
            raise EmbeddingProviderError(
                "HUGGINGFACE_API_KEY (or HF_TOKEN) is required when COMPARABLE_RETRIEVAL_PROVIDER=huggingface."
            )
        embedding_provider: DealEmbeddingProvider = HuggingFaceFeatureExtractionEmbeddingProvider(
            api_key=config.huggingface_api_key,
            model_name=config.huggingface_model,
            base_url=config.huggingface_base_url,
            timeout_seconds=config.timeout_seconds,
        )
        fallback_provider: DealEmbeddingProvider | None = LocalHashEmbeddingProvider(dimensions=config.local_hash_dimensions)
    elif provider in {"local", "hash"}:
        embedding_provider = LocalHashEmbeddingProvider(dimensions=config.local_hash_dimensions)
        fallback_provider = None
    else:
        embedding_provider = (
            HuggingFaceFeatureExtractionEmbeddingProvider(
                api_key=config.huggingface_api_key,
                model_name=config.huggingface_model,
                base_url=config.huggingface_base_url,
                timeout_seconds=config.timeout_seconds,
            )
            if config.huggingface_api_key
            else LocalHashEmbeddingProvider(dimensions=config.local_hash_dimensions)
        )
        fallback_provider = (
            LocalHashEmbeddingProvider(dimensions=config.local_hash_dimensions)
            if config.huggingface_api_key
            else None
        )
    return HybridEmbeddingComparableRetriever(
        embedding_provider=embedding_provider,
        fallback_embedding_provider=fallback_provider,
    )


def _apply_hard_filters(
    request: PricingRecommendationRequest,
    pool: list[PricingInputRecord],
) -> tuple[list[PricingInputRecord], list[str]]:
    notes: list[str] = []
    target_region = request.region.value.lower()
    region_filtered = [record for record in pool if normalized_text(record.sales_region) == target_region]
    product_family_filtered = (
        [
            record
            for record in region_filtered
            if normalized_text(record.primary_product_family) == normalized_text(request.product_family)
        ]
        if request.product_family
        else region_filtered
    )

    if request.product_family and len(product_family_filtered) >= MIN_PRICE_COMPARABLES:
        notes.extend(["exact region filter retained", "exact product_family filter retained"])
        return product_family_filtered, notes
    if len(region_filtered) >= MIN_PRICE_COMPARABLES:
        notes.append("exact region filter retained")
        if request.product_family:
            notes.append("product_family filter broadened due to thin comparable set")
        else:
            notes.append("product_family unavailable on request")
        return region_filtered, notes

    product_only = (
        [
            record
            for record in pool
            if normalized_text(record.primary_product_family) == normalized_text(request.product_family)
        ]
        if request.product_family
        else []
    )
    if request.product_family and len(product_only) >= MIN_PRICE_COMPARABLES:
        notes.extend(["product_family filter retained", "region filter broadened due to thin comparable set"])
        return product_only, notes

    notes.append("region and product_family filters broadened due to thin comparable set")
    return pool, notes


def _build_request_embedding_text(request: PricingRecommendationRequest) -> str:
    lines = [
        f"product_family: {normalized_text(request.product_family) or 'unknown'}",
        f"region: {request.region.value.lower()}",
        f"segment: {request.customer_segment.value}",
        f"lifecycle: {request.lifecycle_type.value}",
        f"bundle: {'bundle' if request.bundle_flag else 'single_product'}",
        f"support_tier: {request.support_tier.value}",
        f"implementation_complexity: {request.implementation_complexity.value}",
        f"term_months: {request.contract_length_months}",
        f"user_count: {request.user_count if request.user_count is not None else 'unknown'}",
        f"annual_transactions: {request.annual_transactions if request.annual_transactions is not None else 'unknown'}",
        f"competitor_present: {request.competitor_present if request.competitor_present is not None else 'unknown'}",
        f"competitor_name: {normalized_text(request.competitor_name) or 'unknown'}",
    ]
    return "\n".join(lines)


def _build_record_embedding_text(record: PricingInputRecord) -> str:
    lines = [
        f"product_family: {normalized_text(record.primary_product_family) or 'unknown'}",
        f"region: {normalized_text(record.sales_region) or 'unknown'}",
        f"segment: {normalized_text(record.segment) or 'unknown'}",
        f"lifecycle: {normalized_text(record.customer_lifecycle_type) or 'unknown'}",
        f"bundle: {'bundle' if record.bundle_flag else 'single_product'}",
        f"support_tier: {normalized_text(record.support_tier_requested) or 'unknown'}",
        f"implementation_complexity: {normalized_text(record.implementation_complexity) or 'unknown'}",
        f"term_months: {record.term_months if record.term_months is not None else 'unknown'}",
        f"user_count: {record.estimated_users if record.estimated_users is not None else 'unknown'}",
        f"annual_transactions: {record.annual_transaction_estimate if record.annual_transaction_estimate is not None else 'unknown'}",
        f"competitor_present: {record.competitor_present_flag}",
        f"competitor_name: {normalized_text(record.primary_competitor_name) or 'unknown'}",
        f"outcome: {normalized_text(record.outcome) or 'unknown'}",
    ]
    return "\n".join(lines)


def _tokenize(text: str) -> list[str]:
    return [token for token in "".join(char.lower() if char.isalnum() else " " for char in text).split() if token]


def _normalize_vector(values: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in values))
    if norm <= 0:
        return values[:]
    return [value / norm for value in values]


def _coerce_embedding_payload(raw: object) -> list[list[float]]:
    if not isinstance(raw, list):
        raise EmbeddingProviderError("Unexpected Hugging Face embedding response shape.")
    if not raw:
        return []
    if all(isinstance(value, (int, float)) for value in raw):
        return [_normalize_vector([float(value) for value in raw])]
    if all(isinstance(item, list) and item and all(isinstance(value, (int, float)) for value in item) for item in raw):
        return [_normalize_vector([float(value) for value in item]) for item in raw]
    vectors: list[list[float]] = []
    for item in raw:
        if not isinstance(item, list) or not item:
            raise EmbeddingProviderError("Unexpected nested Hugging Face embedding response shape.")
        if all(isinstance(value, (int, float)) for value in item):
            vectors.append(_normalize_vector([float(value) for value in item]))
            continue
        token_vectors = [
            [float(value) for value in token_values]
            for token_values in item
            if isinstance(token_values, list) and token_values and all(isinstance(value, (int, float)) for value in token_values)
        ]
        if not token_vectors:
            raise EmbeddingProviderError("Unexpected token-level Hugging Face embedding response shape.")
        dimensions = len(token_vectors[0])
        pooled = [0.0] * dimensions
        for token_vector in token_vectors:
            for index, value in enumerate(token_vector):
                pooled[index] += value
        vectors.append(_normalize_vector([value / len(token_vectors) for value in pooled]))
    return vectors


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    return sum(left_value * right_value for left_value, right_value in zip(left, right, strict=False))


def _blend_similarity_scores(embedding_score: float, alignment_score: float) -> float:
    return (embedding_score * 0.75) + (alignment_score * 0.25)
