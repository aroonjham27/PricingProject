from __future__ import annotations

from dataclasses import dataclass

from .contracts import (
    ComparableDealsResult,
    ContractTermBenchmarksResult,
    PriceBandsResult,
    PricingRecommendationRequest,
    PricingRecommendationResult,
    RecommendationStatus,
    ReliabilityAssessment,
    ReliabilityTier,
    ValidationIssue,
    WinRateImpactResult,
)
from .logic import (
    build_comparable_result,
    compute_price_bands,
    derive_key_influences,
    estimate_win_rate_impact,
    score_recommendation_reliability,
    summarize_common_contract_terms,
    validate_request,
)
from .repository import ContractTermRecord, PricingInputRecord, SemanticPricingRepository
from .retrieval import ComparableRetriever, build_default_comparable_retriever

PRICE_BAND_NEIGHBORHOOD_SIZE = 50


@dataclass(frozen=True)
class AnalysisContext:
    issues: list[ValidationIssue]
    pricing_records: list[PricingInputRecord]
    contract_term_records: list[ContractTermRecord]


class PricingRecommendationService:
    def __init__(
        self,
        repository: SemanticPricingRepository | None = None,
        comparable_retriever: ComparableRetriever | None = None,
    ) -> None:
        self.repository = repository or SemanticPricingRepository()
        self.comparable_retriever = comparable_retriever or build_default_comparable_retriever()
        self._pricing_records = self.repository.load_pricing_inputs()
        self._contract_term_records = self.repository.load_contract_terms()

    def _context(self, request: PricingRecommendationRequest) -> AnalysisContext:
        return AnalysisContext(
            issues=validate_request(request),
            pricing_records=self._pricing_records,
            contract_term_records=self._contract_term_records,
        )

    def get_comparable_deals(self, request: PricingRecommendationRequest) -> ComparableDealsResult:
        context = self._context(request)
        if context.issues:
            return ComparableDealsResult(
                status=RecommendationStatus.INSUFFICIENT_INPUT,
                request=request,
                comparable_deals=[],
                exact_lifecycle_pool_size=0,
                benchmark_pool_size=0,
                applied_filters=[],
                insufficiency_reasons=[issue.message for issue in context.issues],
            )
        scored, exact_pool_size, benchmark_pool_size, applied_filters = self.comparable_retriever.select_scored_comparables(
            request=request,
            records=context.pricing_records,
            require_benchmark_ready=True,
        )
        reasons = [] if len(scored) >= 8 else ["Benchmark-ready comparable set is thin after governed matching."]
        return build_comparable_result(
            request=request,
            scored_comparables=scored,
            exact_lifecycle_pool_size=exact_pool_size,
            benchmark_pool_size=benchmark_pool_size,
            applied_filters=applied_filters,
            insufficiency_reasons=reasons,
        )

    def compute_price_bands(self, request: PricingRecommendationRequest) -> PriceBandsResult:
        comparable_result = self.get_comparable_deals(request)
        if comparable_result.status == RecommendationStatus.INSUFFICIENT_INPUT:
            return PriceBandsResult(
                status=RecommendationStatus.INSUFFICIENT_INPUT,
                request=request,
                comparable_count=0,
                floor=None,
                target=None,
                ceiling=None,
                benchmark_signals=[],
                insufficiency_reasons=comparable_result.insufficiency_reasons,
            )
        scored, _, _, _ = self.comparable_retriever.select_scored_comparables(
            request,
            self._pricing_records,
            require_benchmark_ready=True,
        )
        return compute_price_bands(request, scored[:PRICE_BAND_NEIGHBORHOOD_SIZE])

    def analyze_win_rate_sensitivity(self, request: PricingRecommendationRequest) -> WinRateImpactResult:
        context = self._context(request)
        if context.issues:
            return WinRateImpactResult(
                status=RecommendationStatus.INSUFFICIENT_INPUT,
                request=request,
                baseline_win_rate=None,
                cohort_sample_size=0,
                position_points=[],
                insufficiency_reasons=[issue.message for issue in context.issues],
            )
        price_bands = self.compute_price_bands(request)
        scored, _, _, _ = self.comparable_retriever.select_scored_comparables(
            request=request,
            records=context.pricing_records,
            require_benchmark_ready=False,
        )
        return estimate_win_rate_impact(request, scored, price_bands)

    def summarize_contract_term_benchmarks(self, request: PricingRecommendationRequest) -> ContractTermBenchmarksResult:
        comparable_result = self.get_comparable_deals(request)
        if comparable_result.status == RecommendationStatus.INSUFFICIENT_INPUT:
            return ContractTermBenchmarksResult(
                status=RecommendationStatus.INSUFFICIENT_INPUT,
                request=request,
                comparable_contract_count=0,
                common_contract_lengths=[],
                common_support_tiers=[],
                common_overage_policies=[],
                common_volume_commitments=[],
                custom_terms_share=None,
                median_payment_terms_days=None,
                avg_renewal_uplift_pct=None,
                avg_price_hold_months=None,
                implementation_fee_floor=None,
                implementation_fee_target=None,
                implementation_fee_ceiling=None,
                notes=[],
                insufficiency_reasons=comparable_result.insufficiency_reasons,
            )
        scored, _, _, _ = self.comparable_retriever.select_scored_comparables(
            request,
            self._pricing_records,
            require_benchmark_ready=True,
        )
        return summarize_common_contract_terms(request, scored[:20], self._contract_term_records)

    def generate_pricing_recommendation(self, request: PricingRecommendationRequest) -> PricingRecommendationResult:
        context = self._context(request)
        if context.issues:
            insufficiency_reasons = [issue.message for issue in context.issues]
            comparable_result = ComparableDealsResult(
                status=RecommendationStatus.INSUFFICIENT_INPUT,
                request=request,
                comparable_deals=[],
                exact_lifecycle_pool_size=0,
                benchmark_pool_size=0,
                applied_filters=[],
                insufficiency_reasons=insufficiency_reasons,
            )
            empty_price_bands = PriceBandsResult(
                status=RecommendationStatus.INSUFFICIENT_INPUT,
                request=request,
                comparable_count=0,
                floor=None,
                target=None,
                ceiling=None,
                benchmark_signals=[],
                insufficiency_reasons=insufficiency_reasons,
            )
            empty_win_rate = WinRateImpactResult(
                status=RecommendationStatus.INSUFFICIENT_INPUT,
                request=request,
                baseline_win_rate=None,
                cohort_sample_size=0,
                position_points=[],
                insufficiency_reasons=insufficiency_reasons,
            )
            empty_terms = ContractTermBenchmarksResult(
                status=RecommendationStatus.INSUFFICIENT_INPUT,
                request=request,
                comparable_contract_count=0,
                common_contract_lengths=[],
                common_support_tiers=[],
                common_overage_policies=[],
                common_volume_commitments=[],
                custom_terms_share=None,
                median_payment_terms_days=None,
                avg_renewal_uplift_pct=None,
                avg_price_hold_months=None,
                implementation_fee_floor=None,
                implementation_fee_target=None,
                implementation_fee_ceiling=None,
                notes=[],
                insufficiency_reasons=insufficiency_reasons,
            )
            reliability = ReliabilityAssessment(
                tier=ReliabilityTier.INSUFFICIENT,
                score=0.0,
                factor_scores={"input_validity": 0.0},
                rationale=insufficiency_reasons,
            )
            return PricingRecommendationResult(
                status=RecommendationStatus.INSUFFICIENT_INPUT,
                request=request,
                comparable_deals_result=comparable_result,
                price_bands_result=empty_price_bands,
                win_rate_impact_result=empty_win_rate,
                contract_term_benchmarks_result=empty_terms,
                reliability=reliability,
                key_influences=[],
                insufficiency_reasons=insufficiency_reasons,
            )

        comparable_result = self.get_comparable_deals(request)
        price_bands_result = self.compute_price_bands(request)
        win_rate_result = self.analyze_win_rate_sensitivity(request)
        term_result = self.summarize_contract_term_benchmarks(request)
        reliability = score_recommendation_reliability(
            request=request,
            issues=context.issues,
            comparable_result=comparable_result,
            price_bands_result=price_bands_result,
            win_rate_result=win_rate_result,
            term_result=term_result,
        )
        status = RecommendationStatus.OK
        insufficiency_reasons: list[str] = []
        if price_bands_result.status != RecommendationStatus.OK:
            status = RecommendationStatus.INSUFFICIENT_BENCHMARKS
            insufficiency_reasons.extend(price_bands_result.insufficiency_reasons)
        key_influences = derive_key_influences(
            request=request,
            comparable_result=comparable_result,
            price_bands_result=price_bands_result,
            win_rate_result=win_rate_result,
            term_result=term_result,
        )
        return PricingRecommendationResult(
            status=status,
            request=request,
            comparable_deals_result=comparable_result,
            price_bands_result=price_bands_result,
            win_rate_impact_result=win_rate_result,
            contract_term_benchmarks_result=term_result,
            reliability=reliability,
            key_influences=key_influences,
            insufficiency_reasons=insufficiency_reasons,
        )
