from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from typing import Any


class RecommendationStatus(str, Enum):
    OK = "ok"
    INSUFFICIENT_INPUT = "insufficient_input"
    INSUFFICIENT_BENCHMARKS = "insufficient_benchmarks"


class ReliabilityTier(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INSUFFICIENT = "insufficient"


class CustomerSegment(str, Enum):
    SMB = "smb"
    MID_MARKET = "mid_market"
    ENTERPRISE = "enterprise"
    STRATEGIC = "strategic"


class SalesRegion(str, Enum):
    NA = "NA"
    EMEA = "EMEA"
    APAC = "APAC"
    LATAM = "LATAM"


class LifecycleType(str, Enum):
    NET_NEW = "net_new"
    RENEWAL = "renewal"
    EXPANSION = "expansion"


class ProductBundle(str, Enum):
    SINGLE_PRODUCT = "single_product"
    BUNDLE = "bundle"


class SupportTier(str, Enum):
    STANDARD = "standard"
    PREMIUM = "premium"
    ENTERPRISE = "enterprise"


class ImplementationComplexity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


@dataclass(frozen=True)
class ValidationIssue:
    field_name: str
    code: str
    message: str
    severity: str = "error"


@dataclass(frozen=True)
class PricingRecommendationRequest:
    customer_segment: CustomerSegment
    region: SalesRegion
    lifecycle_type: LifecycleType
    contract_length_months: int
    product_bundle: ProductBundle
    support_tier: SupportTier
    implementation_complexity: ImplementationComplexity
    annual_transactions: int | None = None
    user_count: int | None = None
    competitor_present: bool | None = None
    competitor_name: str | None = None
    product_family: str | None = None
    requested_comparable_count: int = 15

    @property
    def bundle_flag(self) -> bool:
        return self.product_bundle == ProductBundle.BUNDLE

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "PricingRecommendationRequest":
        return cls(
            customer_segment=CustomerSegment(payload["customer_segment"]),
            region=SalesRegion(payload["region"]),
            lifecycle_type=LifecycleType(payload["lifecycle_type"]),
            contract_length_months=int(payload["contract_length_months"]),
            product_bundle=ProductBundle(payload["product_bundle"]),
            support_tier=SupportTier(payload["support_tier"]),
            implementation_complexity=ImplementationComplexity(payload["implementation_complexity"]),
            annual_transactions=int(payload["annual_transactions"]) if payload.get("annual_transactions") is not None else None,
            user_count=int(payload["user_count"]) if payload.get("user_count") is not None else None,
            competitor_present=payload.get("competitor_present"),
            competitor_name=payload.get("competitor_name"),
            product_family=payload.get("product_family"),
            requested_comparable_count=int(payload.get("requested_comparable_count", 15)),
        )


@dataclass(frozen=True)
class ComparableDeal:
    opportunity_id: int
    opportunity_external_id: str
    account_name: str
    segment: str
    sales_region: str
    lifecycle_type: str
    outcome: str
    match_score: float
    matched_on: list[str]
    term_months: int | None
    user_count: int | None
    annual_transactions: int | None
    primary_product_family: str | None
    bundle_flag: bool
    support_tier: str | None
    implementation_complexity: str | None
    competitor_present: bool
    primary_competitor_name: str | None
    total_contract_value: float | None
    annualized_contract_value: float | None
    implementation_fee: float | None
    effective_discount_pct: float | None
    price_per_user: float | None
    price_per_1000_transactions: float | None
    pricing_benchmark_ready_flag: bool
    mature_pricing_flag: bool
    pricing_detail_completeness_pct: float | None
    term_detail_completeness_pct: float | None
    data_reliability_tier: str | None


@dataclass(frozen=True)
class ComparableDealsResult:
    status: RecommendationStatus
    request: PricingRecommendationRequest
    comparable_deals: list[ComparableDeal]
    exact_lifecycle_pool_size: int
    benchmark_pool_size: int
    applied_filters: list[str]
    insufficiency_reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BenchmarkSignal:
    signal_name: str
    metric_name: str
    coverage_count: int
    floor_value: float
    target_value: float
    ceiling_value: float
    weight: float
    notes: str


@dataclass(frozen=True)
class PricePoint:
    annualized_value: float
    implementation_fee: float
    total_contract_value: float


@dataclass(frozen=True)
class PriceBandsResult:
    status: RecommendationStatus
    request: PricingRecommendationRequest
    comparable_count: int
    floor: PricePoint | None
    target: PricePoint | None
    ceiling: PricePoint | None
    benchmark_signals: list[BenchmarkSignal]
    insufficiency_reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class WinRateAssociationPoint:
    price_position: str
    annualized_value: float
    total_contract_value: float
    sample_size: int
    associated_win_rate: float | None
    avg_discount_pct: float | None
    notes: str


@dataclass(frozen=True)
class WinRateImpactResult:
    status: RecommendationStatus
    request: PricingRecommendationRequest
    baseline_win_rate: float | None
    cohort_sample_size: int
    position_points: list[WinRateAssociationPoint]
    insufficiency_reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class DistributionItem:
    value: str
    count: int
    share: float


@dataclass(frozen=True)
class ContractTermBenchmarksResult:
    status: RecommendationStatus
    request: PricingRecommendationRequest
    comparable_contract_count: int
    common_contract_lengths: list[DistributionItem]
    common_support_tiers: list[DistributionItem]
    common_overage_policies: list[DistributionItem]
    common_volume_commitments: list[DistributionItem]
    custom_terms_share: float | None
    median_payment_terms_days: float | None
    avg_renewal_uplift_pct: float | None
    avg_price_hold_months: float | None
    implementation_fee_floor: float | None
    implementation_fee_target: float | None
    implementation_fee_ceiling: float | None
    notes: list[str] = field(default_factory=list)
    insufficiency_reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ReliabilityAssessment:
    tier: ReliabilityTier
    score: float
    factor_scores: dict[str, float]
    rationale: list[str]


@dataclass(frozen=True)
class PricingRecommendationResult:
    status: RecommendationStatus
    request: PricingRecommendationRequest
    comparable_deals_result: ComparableDealsResult
    price_bands_result: PriceBandsResult
    win_rate_impact_result: WinRateImpactResult
    contract_term_benchmarks_result: ContractTermBenchmarksResult
    reliability: ReliabilityAssessment
    key_influences: list[str]
    insufficiency_reasons: list[str] = field(default_factory=list)


def to_serializable(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {key: to_serializable(item) for key, item in asdict(value).items()}
    if isinstance(value, dict):
        return {key: to_serializable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [to_serializable(item) for item in value]
    return value
