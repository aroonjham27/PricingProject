from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
import math
import random
from typing import Any


@dataclass(frozen=True)
class GenerationConfig:
    seed: int = 20260414
    account_count: int = 1000
    target_win_rate: float = 0.40
    dataset_version: str = "module3_seed_v1"


@dataclass
class GeneratedDataset:
    tables: dict[str, list[dict[str, Any]]]
    manifest: dict[str, Any]


@dataclass(frozen=True)
class ProductProfile:
    product_id: int
    sku: str
    name: str
    family: str
    pricing_model: str
    is_bundle: bool
    base_fee: float
    per_user_rate: float
    per_transaction_fee: float


@dataclass
class AccountContext:
    account_id: int
    account_external_id: str
    account_name: str
    segment: str
    sales_region: str
    customer_status: str
    employee_band: str
    annual_revenue_band: str
    country_code: str
    size_score: float
    employee_estimate: int
    annual_revenue_estimate: float
    parent_account_id: int | None
    industry: str


@dataclass
class OpportunityContext:
    opportunity_id: int
    opportunity_external_id: str
    account: AccountContext
    lifecycle_type: str
    close_date: date
    created_date: date
    expected_start_date: date | None
    contract_length_months: int | None
    estimated_users: int | None
    annual_transactions: int | None
    implementation_complexity: str | None
    support_tier: str | None
    competitor_pressure_score: float
    competitor_ids: list[int]
    selected_products: list[int]
    has_transactional_component: bool
    recurring_subscription_base: float
    support_fee_base: float
    implementation_fee_base: float
    transaction_fee_per_unit_base: float | None
    committed_transaction_volume: int | None
    final_discount_pct: float | None
    raw_score: float
    budget_strain: float
    stage_name: str
    outcome: str = ""
    total_quote_amount: float | None = None


SEGMENT_WEIGHTS = (
    ("smb", 0.33),
    ("mid_market", 0.29),
    ("enterprise", 0.25),
    ("strategic", 0.13),
)

REGION_WEIGHTS = (
    ("na", 0.47),
    ("emea", 0.25),
    ("apac", 0.18),
    ("latam", 0.10),
)

INDUSTRIES = (
    "Logistics",
    "Manufacturing",
    "Retail",
    "Consumer Goods",
    "Automotive",
    "Industrial Equipment",
    "Pharma",
    "Food & Beverage",
    "Freight Brokerage",
    "Third-Party Logistics",
)

COUNTRIES_BY_REGION = {
    "na": ("US", "CA", "MX"),
    "emea": ("GB", "DE", "NL", "FR", "AE"),
    "apac": ("SG", "AU", "JP", "IN"),
    "latam": ("BR", "CL", "CO", "PE"),
}

ACCOUNT_NAME_PREFIXES = (
    "Northstar",
    "Harbor",
    "Atlas",
    "Summit",
    "Granite",
    "Meridian",
    "Apex",
    "Bluewave",
    "Ironwood",
    "Crescent",
    "Pioneer",
    "Vector",
)

ACCOUNT_NAME_SUFFIXES = (
    "Logistics",
    "Trade Group",
    "Distribution",
    "Supply Co",
    "Global Freight",
    "Cargo Systems",
    "Commerce Partners",
    "Industrial",
    "Retail Holdings",
    "Operations",
)

COMPETITOR_ROWS = (
    (1, "GlobalFlow", "platform"),
    (2, "ShipChain Pro", "point_solution"),
    (3, "TradeMatrix", "platform"),
    (4, "PortVision", "analytics"),
    (5, "RouteSphere", "point_solution"),
    (6, "CustomsPilot", "compliance"),
)

PRODUCT_PROFILES = {
    1: ProductProfile(1, "GT-CORE", "Trade Control Tower", "visibility", "subscription", False, 14000, 68, 0.0),
    2: ProductProfile(2, "GT-CUST", "Customs Compliance Manager", "compliance", "subscription", False, 5500, 24, 0.0),
    3: ProductProfile(3, "GT-SCOL", "Supplier Collaboration Hub", "collaboration", "subscription", False, 4000, 18, 0.0),
    4: ProductProfile(4, "GT-AI", "Shipment Exception AI", "automation", "transactional", False, 0, 0.0, 0.0105),
    5: ProductProfile(5, "GT-ANLY", "Procurement Analytics Studio", "analytics", "subscription", False, 6000, 22, 0.0),
    6: ProductProfile(6, "GT-API", "API Integration Pack", "integration", "services", False, 12000, 0.0, 0.0),
    7: ProductProfile(7, "GT-SUP", "Premium Support", "support", "support", False, 0, 0.0, 0.0),
    8: ProductProfile(8, "GT-IMP", "Implementation Services", "services", "services", False, 0, 0.0, 0.0),
    9: ProductProfile(9, "GT-BNDL", "Global Trade Suite Bundle", "bundle", "subscription", True, 24000, 118, 0.0),
    10: ProductProfile(10, "GT-RENEW", "Renewal Optimization Add-On", "analytics", "subscription", False, 3000, 14, 0.0),
}

WIN_REASONS = (
    "Global rollout fit and clear ROI case",
    "Best workflow match for cross-border operations",
    "Executive alignment and stronger services plan",
    "Incumbent relationship and lower switching risk",
    "Better analytics vision for renewal planning",
)


def weighted_choice(rng: random.Random, weighted_values: tuple[tuple[Any, float], ...]) -> Any:
    total_weight = sum(weight for _, weight in weighted_values)
    threshold = rng.random() * total_weight
    running_total = 0.0
    for value, weight in weighted_values:
        running_total += weight
        if running_total >= threshold:
            return value
    return weighted_values[-1][0]


def clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def add_months(base_date: date, months: int) -> date:
    year = base_date.year + (base_date.month - 1 + months) // 12
    month = (base_date.month - 1 + months) % 12 + 1
    month_lengths = (
        31,
        29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28,
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    )
    day = min(base_date.day, month_lengths[month - 1])
    return date(year, month, day)


def random_date_between(rng: random.Random, start: date, end: date) -> date:
    delta_days = (end - start).days
    return start + timedelta(days=rng.randint(0, delta_days))


def maybe_null(rng: random.Random, value: Any, probability: float) -> Any:
    return None if rng.random() < probability else value


def make_account_name(index: int) -> str:
    prefix = ACCOUNT_NAME_PREFIXES[index % len(ACCOUNT_NAME_PREFIXES)]
    suffix = ACCOUNT_NAME_SUFFIXES[(index * 3) % len(ACCOUNT_NAME_SUFFIXES)]
    return f"{prefix} {suffix}"


def build_products() -> list[dict[str, Any]]:
    return [
        {
            "product_id": profile.product_id,
            "product_sku": profile.sku,
            "product_name": profile.name,
            "product_family": profile.family,
            "pricing_model": profile.pricing_model,
            "is_bundle": profile.is_bundle,
            "is_active": True,
            "launch_date": date(2020, 1, 1) if profile.product_id < 9 else date(2022, 6, 1),
            "retire_date": None,
        }
        for profile in PRODUCT_PROFILES.values()
    ]


def build_competitors() -> list[dict[str, Any]]:
    return [
        {
            "competitor_id": competitor_id,
            "competitor_name": competitor_name,
            "competitor_category": competitor_category,
            "is_active": True,
        }
        for competitor_id, competitor_name, competitor_category in COMPETITOR_ROWS
    ]


def build_accounts(config: GenerationConfig, rng: random.Random) -> list[AccountContext]:
    accounts: list[AccountContext] = []
    for index in range(1, config.account_count + 1):
        segment = weighted_choice(rng, SEGMENT_WEIGHTS)
        sales_region = weighted_choice(rng, REGION_WEIGHTS)
        industry = INDUSTRIES[index % len(INDUSTRIES)]
        country_code = COUNTRIES_BY_REGION[sales_region][index % len(COUNTRIES_BY_REGION[sales_region])]

        size_base = {"smb": 1.0, "mid_market": 2.4, "enterprise": 5.3, "strategic": 9.0}[segment]
        size_score = round(size_base + rng.uniform(-0.25, 0.65), 3)
        employee_ranges = {
            "smb": (35, 220),
            "mid_market": (200, 1200),
            "enterprise": (1200, 6500),
            "strategic": (5000, 28000),
        }
        revenue_ranges = {
            "smb": (8_000_000, 60_000_000),
            "mid_market": (60_000_000, 350_000_000),
            "enterprise": (350_000_000, 2_200_000_000),
            "strategic": (2_000_000_000, 18_000_000_000),
        }
        employee_estimate = rng.randint(*employee_ranges[segment])
        annual_revenue_estimate = rng.uniform(*revenue_ranges[segment])
        employee_band = {
            "smb": "50-249",
            "mid_market": "250-999",
            "enterprise": "1000-4999",
            "strategic": "5000+",
        }[segment]
        annual_revenue_band = {
            "smb": "$10M-$50M",
            "mid_market": "$50M-$250M",
            "enterprise": "$250M-$1B",
            "strategic": "$1B+",
        }[segment]
        status_weights = {
            "smb": (("prospect", 0.48), ("customer", 0.44), ("former_customer", 0.08)),
            "mid_market": (("prospect", 0.42), ("customer", 0.50), ("former_customer", 0.08)),
            "enterprise": (("prospect", 0.35), ("customer", 0.57), ("former_customer", 0.08)),
            "strategic": (("prospect", 0.26), ("customer", 0.66), ("former_customer", 0.08)),
        }
        customer_status = weighted_choice(rng, status_weights[segment])
        accounts.append(
            AccountContext(
                account_id=index,
                account_external_id=f"ACC-{index:04d}",
                account_name=make_account_name(index),
                segment=segment,
                sales_region=sales_region,
                customer_status=customer_status,
                employee_band=employee_band,
                annual_revenue_band=annual_revenue_band,
                country_code=country_code,
                size_score=size_score,
                employee_estimate=employee_estimate,
                annual_revenue_estimate=annual_revenue_estimate,
                parent_account_id=None,
                industry=industry,
            )
        )
    return accounts


def expected_opportunity_count(account: AccountContext, rng: random.Random) -> int:
    base = {"smb": 1.25, "mid_market": 1.85, "enterprise": 2.6, "strategic": 3.3}[account.segment]
    if account.customer_status == "customer":
        base += 0.75
    elif account.customer_status == "former_customer":
        base += 0.2
    return max(1, int(math.floor(base + rng.random() * 1.5)))


def choose_lifecycle(account: AccountContext, rng: random.Random) -> str:
    if account.customer_status == "prospect":
        return weighted_choice(rng, (("net_new", 0.92), ("expansion", 0.05), ("renewal", 0.03)))
    if account.customer_status == "customer":
        return weighted_choice(rng, (("net_new", 0.25), ("renewal", 0.44), ("expansion", 0.31)))
    return weighted_choice(rng, (("net_new", 0.64), ("renewal", 0.08), ("expansion", 0.28)))


def choose_term_length(segment: str, lifecycle_type: str, rng: random.Random) -> int | None:
    weighted_values = {
        "net_new": {
            "smb": ((12, 0.56), (24, 0.28), (36, 0.12), (48, 0.03), (60, 0.01)),
            "mid_market": ((12, 0.35), (24, 0.35), (36, 0.22), (48, 0.06), (60, 0.02)),
            "enterprise": ((12, 0.18), (24, 0.34), (36, 0.30), (48, 0.12), (60, 0.06)),
            "strategic": ((12, 0.10), (24, 0.28), (36, 0.32), (48, 0.18), (60, 0.12)),
        },
        "renewal": {
            "smb": ((12, 0.65), (24, 0.24), (36, 0.09), (48, 0.02)),
            "mid_market": ((12, 0.48), (24, 0.32), (36, 0.15), (48, 0.05)),
            "enterprise": ((12, 0.30), (24, 0.36), (36, 0.22), (48, 0.08), (60, 0.04)),
            "strategic": ((12, 0.22), (24, 0.30), (36, 0.26), (48, 0.14), (60, 0.08)),
        },
        "expansion": {
            "smb": ((12, 0.55), (24, 0.28), (36, 0.12), (48, 0.05)),
            "mid_market": ((12, 0.32), (24, 0.36), (36, 0.24), (48, 0.08)),
            "enterprise": ((12, 0.15), (24, 0.34), (36, 0.28), (48, 0.15), (60, 0.08)),
            "strategic": ((12, 0.08), (24, 0.26), (36, 0.30), (48, 0.20), (60, 0.16)),
        },
    }
    return weighted_choice(rng, weighted_values[lifecycle_type][segment])


def choose_support_tier(segment: str, rng: random.Random) -> str:
    return weighted_choice(
        rng,
        {
            "smb": (("standard", 0.76), ("premium", 0.22), ("enterprise", 0.02)),
            "mid_market": (("standard", 0.42), ("premium", 0.48), ("enterprise", 0.10)),
            "enterprise": (("standard", 0.14), ("premium", 0.55), ("enterprise", 0.31)),
            "strategic": (("standard", 0.04), ("premium", 0.36), ("enterprise", 0.60)),
        }[segment],
    )


def choose_product_mix(account: AccountContext, lifecycle_type: str, rng: random.Random) -> tuple[list[int], bool]:
    selected: list[int] = []
    use_bundle = account.segment in {"enterprise", "strategic"} and lifecycle_type != "renewal" and rng.random() < 0.28
    selected.append(9 if use_bundle else 1)

    if not use_bundle and rng.random() < (0.54 if lifecycle_type == "net_new" else 0.36):
        selected.append(2)
    if rng.random() < (0.42 if account.segment in {"mid_market", "enterprise", "strategic"} else 0.18):
        selected.append(3)
    if rng.random() < (0.34 if lifecycle_type == "renewal" else 0.57):
        selected.append(4)
    if rng.random() < (0.48 if account.segment in {"enterprise", "strategic"} else 0.20):
        selected.append(5)
    if rng.random() < (0.55 if account.segment in {"enterprise", "strategic"} else 0.18):
        selected.append(6)
    if lifecycle_type in {"renewal", "expansion"} and rng.random() < 0.46:
        selected.append(10)

    unique_selected: list[int] = []
    for product_id in selected:
        if product_id not in unique_selected:
            unique_selected.append(product_id)
    return unique_selected[:5], use_bundle


def choose_complexity(segment: str, lifecycle_type: str, selected_products: list[int], rng: random.Random) -> str:
    complexity_score = {"smb": 0.2, "mid_market": 0.45, "enterprise": 0.7, "strategic": 0.88}[segment]
    complexity_score += 0.12 if lifecycle_type == "net_new" else -0.08 if lifecycle_type == "renewal" else 0.02
    complexity_score += 0.10 if 6 in selected_products else 0.0
    complexity_score += 0.08 if 9 in selected_products else 0.0
    complexity_score += 0.04 * max(0, len(selected_products) - 2)
    complexity_score += rng.uniform(-0.12, 0.12)
    if complexity_score < 0.42:
        return "low"
    if complexity_score < 0.76:
        return "medium"
    return "high"


def weighted_sample_distinct(
    rng: random.Random,
    weighted_options: list[tuple[int, float]],
    count: int,
) -> list[int]:
    selected: list[int] = []
    available = weighted_options[:]
    for _ in range(min(count, len(available))):
        total = sum(weight for _, weight in available)
        pivot = rng.random() * total
        running = 0.0
        chosen_index = 0
        for index, (_, weight) in enumerate(available):
            running += weight
            if running >= pivot:
                chosen_index = index
                break
        selected_value, _ = available.pop(chosen_index)
        selected.append(selected_value)
    return selected


def choose_competitors(account: AccountContext, lifecycle_type: str, rng: random.Random) -> tuple[list[int], float]:
    base_counts = {
        "smb": (0, 1, 2),
        "mid_market": (1, 2, 2),
        "enterprise": (1, 2, 3),
        "strategic": (1, 2, 3),
    }[account.segment]
    competitor_count = rng.choice(base_counts)
    if lifecycle_type == "renewal" and competitor_count > 0 and rng.random() < 0.45:
        competitor_count -= 1

    regional_weights = {
        "na": {1: 1.4, 2: 1.2, 3: 1.0, 4: 0.8, 5: 1.0, 6: 0.7},
        "emea": {1: 1.2, 2: 0.9, 3: 1.3, 4: 0.8, 5: 0.7, 6: 1.1},
        "apac": {1: 0.9, 2: 1.0, 3: 1.2, 4: 1.0, 5: 1.3, 6: 0.8},
        "latam": {1: 1.1, 2: 0.8, 3: 0.9, 4: 0.7, 5: 1.2, 6: 1.1},
    }
    weighted_options = [(competitor_id, regional_weights[account.sales_region][competitor_id]) for competitor_id, _, _ in COMPETITOR_ROWS]
    competitor_ids = weighted_sample_distinct(rng, weighted_options, competitor_count)
    pressure = clamp(0.12 + competitor_count * 0.18 + rng.uniform(-0.08, 0.16), 0.0, 1.0)
    if lifecycle_type == "renewal":
        pressure = clamp(pressure - 0.08, 0.0, 1.0)
    if account.segment in {"enterprise", "strategic"}:
        pressure = clamp(pressure + 0.08, 0.0, 1.0)
    return competitor_ids, round(pressure, 2)


def compute_opportunity_contexts(accounts: list[AccountContext], config: GenerationConfig, rng: random.Random) -> list[OpportunityContext]:
    contexts: list[OpportunityContext] = []
    opportunity_id = 1
    for account in accounts:
        for _ in range(expected_opportunity_count(account, rng)):
            lifecycle_type = choose_lifecycle(account, rng)
            close_date = random_date_between(rng, date(2023, 1, 1), date(2025, 12, 20))
            sales_cycle_days = {
                "net_new": rng.randint(45, 210),
                "renewal": rng.randint(20, 90),
                "expansion": rng.randint(30, 140),
            }[lifecycle_type]
            created_date = close_date - timedelta(days=sales_cycle_days)
            expected_start_date = close_date + timedelta(days=rng.randint(15, 75))
            selected_products, _ = choose_product_mix(account, lifecycle_type, rng)
            contract_length_months = choose_term_length(account.segment, lifecycle_type, rng)

            user_ranges = {
                "smb": (18, 160),
                "mid_market": (140, 900),
                "enterprise": (900, 6500),
                "strategic": (4500, 18000),
            }
            tx_ranges = {
                "smb": (60_000, 380_000),
                "mid_market": (250_000, 1_800_000),
                "enterprise": (1_100_000, 8_000_000),
                "strategic": (5_000_000, 24_000_000),
            }
            estimated_users = rng.randint(*user_ranges[account.segment])
            annual_transactions = rng.randint(*tx_ranges[account.segment])
            if lifecycle_type == "renewal":
                estimated_users = int(estimated_users * rng.uniform(0.82, 1.08))
                annual_transactions = int(annual_transactions * rng.uniform(0.88, 1.12))
            elif lifecycle_type == "expansion":
                estimated_users = int(estimated_users * rng.uniform(1.02, 1.35))
                annual_transactions = int(annual_transactions * rng.uniform(1.03, 1.40))

            competitor_ids, competitor_pressure_score = choose_competitors(account, lifecycle_type, rng)
            support_tier = choose_support_tier(account.segment, rng)
            implementation_complexity = choose_complexity(account.segment, lifecycle_type, selected_products, rng)
            size_multiplier = {"smb": 0.92, "mid_market": 1.0, "enterprise": 1.10, "strategic": 1.18}[account.segment]

            recurring_subscription_base = 0.0
            transaction_fee_per_unit_base = None
            committed_transaction_volume = None
            has_transactional_component = 4 in selected_products
            for product_id in selected_products:
                profile = PRODUCT_PROFILES[product_id]
                if product_id == 4:
                    tx_rate = profile.per_transaction_fee * rng.uniform(0.92, 1.18) / math.sqrt(size_multiplier)
                    transaction_fee_per_unit_base = round(tx_rate, 5)
                    committed_transaction_volume = int(annual_transactions * rng.uniform(0.78, 0.96))
                    recurring_subscription_base += committed_transaction_volume * tx_rate
                elif product_id == 6:
                    recurring_subscription_base += profile.base_fee * rng.uniform(0.85, 1.25)
                else:
                    recurring_subscription_base += (
                        profile.base_fee * size_multiplier
                        + estimated_users * profile.per_user_rate * rng.uniform(0.84, 1.18) * size_multiplier
                    )

            support_fee_base = recurring_subscription_base * {
                "standard": 0.08,
                "premium": 0.13,
                "enterprise": 0.18,
            }[support_tier]
            implementation_base_ratio = {"low": 0.09, "medium": 0.16, "high": 0.24}[implementation_complexity]
            implementation_fee_base = recurring_subscription_base * implementation_base_ratio + {
                "low": 4_000,
                "medium": 16_000,
                "high": 42_000,
            }[implementation_complexity]
            if lifecycle_type == "renewal":
                implementation_fee_base *= 0.32
            elif lifecycle_type == "expansion":
                implementation_fee_base *= 0.68

            term_bonus = {12: 0.0, 24: 2.0, 36: 4.0, 48: 5.5, 60: 7.0}.get(contract_length_months, 0.0)
            discount_anchor = {
                "smb": 5.0,
                "mid_market": 7.5,
                "enterprise": 10.5,
                "strategic": 12.5,
            }[account.segment]
            discount_anchor += {"net_new": 0.8, "renewal": -1.4, "expansion": 0.3}[lifecycle_type]
            discount_anchor += term_bonus
            discount_anchor += competitor_pressure_score * 9.0
            discount_anchor += {"low": 0.0, "medium": 1.0, "high": 2.0}[implementation_complexity]
            final_discount_pct = round(clamp(discount_anchor + rng.gauss(0, 2.4), 0.0, 31.5), 2)

            years = max(1, round((contract_length_months or 12) / 12))
            implied_tcv = (
                recurring_subscription_base * (1 - final_discount_pct / 100) * years
                + support_fee_base * (1 - final_discount_pct / 130) * years
                + implementation_fee_base
            )
            budget_strain = implied_tcv / max(account.annual_revenue_estimate, 1.0)

            raw_score = 0.0
            raw_score += {"net_new": -0.03, "renewal": 0.55, "expansion": 0.10}[lifecycle_type]
            raw_score += {"smb": -0.05, "mid_market": 0.03, "enterprise": 0.06, "strategic": 0.09}[account.segment]
            raw_score += {"low": 0.12, "medium": 0.02, "high": -0.18}[implementation_complexity]
            raw_score += 0.30 * (final_discount_pct / 20.0)
            raw_score -= 0.62 * competitor_pressure_score
            raw_score -= min(0.35, budget_strain * 8.0)
            if lifecycle_type == "renewal" and account.customer_status == "customer":
                raw_score += 0.18
            raw_score += rng.gauss(0, 0.26)

            contexts.append(
                OpportunityContext(
                    opportunity_id=opportunity_id,
                    opportunity_external_id=f"OPP-{opportunity_id:05d}",
                    account=account,
                    lifecycle_type=lifecycle_type,
                    close_date=close_date,
                    created_date=created_date,
                    expected_start_date=expected_start_date,
                    contract_length_months=contract_length_months,
                    estimated_users=estimated_users,
                    annual_transactions=annual_transactions,
                    implementation_complexity=implementation_complexity,
                    support_tier=support_tier,
                    competitor_pressure_score=competitor_pressure_score,
                    competitor_ids=competitor_ids,
                    selected_products=selected_products,
                    has_transactional_component=has_transactional_component,
                    recurring_subscription_base=round(recurring_subscription_base, 2),
                    support_fee_base=round(support_fee_base, 2),
                    implementation_fee_base=round(implementation_fee_base, 2),
                    transaction_fee_per_unit_base=transaction_fee_per_unit_base,
                    committed_transaction_volume=committed_transaction_volume,
                    final_discount_pct=final_discount_pct,
                    raw_score=raw_score,
                    budget_strain=budget_strain,
                    stage_name="Closed Lost",
                )
            )
            opportunity_id += 1

    sorted_contexts = sorted(contexts, key=lambda item: item.raw_score, reverse=True)
    target_wins = int(round(len(sorted_contexts) * config.target_win_rate))
    winning_ids = {context.opportunity_id for context in sorted_contexts[:target_wins]}

    for context in contexts:
        context.outcome = "won" if context.opportunity_id in winning_ids else "lost"
        context.stage_name = "Closed Won" if context.outcome == "won" else "Closed Lost"
        if context.outcome == "lost" and rng.random() < 0.26:
            context.contract_length_months = maybe_null(rng, context.contract_length_months, 0.65)
        if context.outcome == "lost" and rng.random() < 0.18:
            context.estimated_users = maybe_null(rng, context.estimated_users, 0.55)
        if context.outcome == "lost" and rng.random() < 0.20:
            context.annual_transactions = maybe_null(rng, context.annual_transactions, 0.60)

    return contexts


def line_discount(context: OpportunityContext, rng: random.Random) -> float:
    if context.final_discount_pct is None:
        return 0.0
    return round(clamp(context.final_discount_pct + rng.uniform(-2.2, 2.2), 0.0, 34.0), 2)


def build_dataset(config: GenerationConfig) -> GeneratedDataset:
    rng = random.Random(config.seed)
    accounts = build_accounts(config, rng)
    opportunities = compute_opportunity_contexts(accounts, config, rng)

    account_rows: list[dict[str, Any]] = []
    for account in accounts:
        account_rows.append(
            {
                "account_id": account.account_id,
                "account_external_id": account.account_external_id,
                "account_name": account.account_name,
                "parent_account_id": account.parent_account_id,
                "segment": account.segment,
                "industry": account.industry,
                "sales_region": account.sales_region,
                "country_code": account.country_code,
                "employee_band": account.employee_band,
                "annual_revenue_band": account.annual_revenue_band,
                "customer_status": account.customer_status,
            }
        )

    line_item_rows: list[dict[str, Any]] = []
    opportunity_rows: list[dict[str, Any]] = []
    opportunity_competitor_rows: list[dict[str, Any]] = []
    price_snapshot_rows: list[dict[str, Any]] = []
    contract_rows: list[dict[str, Any]] = []
    contract_term_rows: list[dict[str, Any]] = []
    win_loss_rows: list[dict[str, Any]] = []
    usage_metric_rows: list[dict[str, Any]] = []

    line_item_id = 1
    opportunity_competitor_id = 1
    price_snapshot_id = 1
    contract_id = 1
    contract_term_id = 1
    usage_metric_id = 1

    for context in opportunities:
        support_fee_after_discount = round(context.support_fee_base * (1 - (context.final_discount_pct or 0) / 135), 2)
        implementation_fee_after_discount = round(
            context.implementation_fee_base * (1 - min((context.final_discount_pct or 0) / 5, 8) / 100),
            2,
        )
        line_number = 1
        non_service_product_ids: list[int] = []

        for position, product_id in enumerate(context.selected_products):
            profile = PRODUCT_PROFILES[product_id]
            current_line_discount = line_discount(context, rng)
            annualized_amount = 0.0
            implementation_fee = 0.0
            transaction_fee_per_unit = None
            committed_volume = None
            quantity = context.estimated_users or 0
            unit_price = None
            line_role = "base" if position == 0 else "add_on"

            if product_id == 4:
                committed_volume = context.committed_transaction_volume
                transaction_fee_per_unit = round(
                    (context.transaction_fee_per_unit_base or profile.per_transaction_fee)
                    * (1 - current_line_discount / 150),
                    5,
                )
                quantity = committed_volume
                unit_price = transaction_fee_per_unit
                annualized_amount = round((committed_volume or 0) * transaction_fee_per_unit, 2)
            elif product_id == 6:
                line_role = "services"
                quantity = 1
                unit_price = round(context.implementation_fee_base * 0.16, 2)
                annualized_amount = round(profile.base_fee * rng.uniform(0.9, 1.25), 2)
            else:
                profile_multiplier = {"smb": 0.92, "mid_market": 1.0, "enterprise": 1.08, "strategic": 1.16}[context.account.segment]
                annualized_amount = round(
                    (
                        profile.base_fee * profile_multiplier
                        + (context.estimated_users or 0) * profile.per_user_rate * profile_multiplier
                    )
                    * (1 - current_line_discount / 100)
                    * rng.uniform(0.84, 1.10),
                    2,
                )
                quantity = max(1, context.estimated_users or 1)
                unit_price = round(annualized_amount / quantity, 2)

            if profile.pricing_model not in {"services", "support"}:
                non_service_product_ids.append(product_id)

            line_item_rows.append(
                {
                    "line_item_id": line_item_id,
                    "opportunity_id": context.opportunity_id,
                    "product_id": product_id,
                    "line_number": line_number,
                    "line_role": line_role,
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "annualized_amount": annualized_amount,
                    "implementation_fee": implementation_fee,
                    "transaction_fee_per_unit": transaction_fee_per_unit,
                    "committed_transaction_volume": committed_volume,
                    "discount_pct": current_line_discount,
                    "included_in_bundle": product_id != 9 and 9 in context.selected_products,
                }
            )
            line_item_id += 1
            line_number += 1

        if context.implementation_fee_base > 0:
            line_item_rows.append(
                {
                    "line_item_id": line_item_id,
                    "opportunity_id": context.opportunity_id,
                    "product_id": 8,
                    "line_number": line_number,
                    "line_role": "services",
                    "quantity": 1,
                    "unit_price": implementation_fee_after_discount,
                    "annualized_amount": 0.0,
                    "implementation_fee": implementation_fee_after_discount,
                    "transaction_fee_per_unit": None,
                    "committed_transaction_volume": None,
                    "discount_pct": round(max((context.final_discount_pct or 0) - 2.0, 0.0), 2),
                    "included_in_bundle": False,
                }
            )
            line_item_id += 1
            line_number += 1

        line_item_rows.append(
            {
                "line_item_id": line_item_id,
                "opportunity_id": context.opportunity_id,
                "product_id": 7,
                "line_number": line_number,
                "line_role": "support",
                "quantity": 1,
                "unit_price": support_fee_after_discount,
                "annualized_amount": support_fee_after_discount,
                "implementation_fee": 0.0,
                "transaction_fee_per_unit": None,
                "committed_transaction_volume": None,
                "discount_pct": round(max((context.final_discount_pct or 0) - 1.5, 0.0), 2),
                "included_in_bundle": False,
            }
        )
        line_item_id += 1

        snapshot_count = (
            weighted_choice(rng, ((3, 0.45), (4, 0.55)))
            if context.outcome == "won"
            else weighted_choice(rng, ((0, 0.18), (1, 0.33), (2, 0.33), (3, 0.16)))
        )
        pricing_stages = ("initial", "negotiation", "approval", "final") if context.outcome == "won" else ("initial", "negotiation", "approval")

        years = max(1, round((context.contract_length_months or 12) / 12))
        for version in range(1, snapshot_count + 1):
            stage = pricing_stages[version - 1]
            if context.outcome == "won":
                stage_discount = max((context.final_discount_pct or 0) - (snapshot_count - version) * rng.uniform(1.4, 3.0), 0.0)
            else:
                stage_discount = max((context.final_discount_pct or 0) - (snapshot_count - version) * rng.uniform(0.8, 2.2), 0.0)
            annual_subscription_fee = round(context.recurring_subscription_base * (1 - stage_discount / 100), 2)
            support_fee = round(context.support_fee_base * (1 - stage_discount / 130), 2)
            implementation_fee = round(context.implementation_fee_base * (1 - min(stage_discount / 5, 7.0) / 100), 2)
            tx_fee = (
                round((context.transaction_fee_per_unit_base or 0.0) * (1 - stage_discount / 150), 5)
                if context.transaction_fee_per_unit_base
                else None
            )
            tcv = round((annual_subscription_fee + support_fee) * years + implementation_fee, 2)
            if tx_fee and context.committed_transaction_volume:
                tcv = round(tcv + tx_fee * context.committed_transaction_volume * years, 2)
            snapshot_date = context.created_date + timedelta(
                days=max(3, int((context.close_date - context.created_date).days * version / max(snapshot_count, 1)) - 4)
            )
            price_snapshot_rows.append(
                {
                    "price_snapshot_id": price_snapshot_id,
                    "opportunity_id": context.opportunity_id,
                    "snapshot_version": version,
                    "snapshot_date": snapshot_date,
                    "pricing_stage": stage,
                    "total_contract_value": tcv if context.outcome == "won" or version == snapshot_count else maybe_null(rng, tcv, 0.08),
                    "annual_subscription_fee": annual_subscription_fee if context.outcome == "won" or rng.random() > 0.18 else None,
                    "implementation_fee": implementation_fee if context.outcome == "won" or rng.random() > 0.28 else None,
                    "support_fee": support_fee if context.outcome == "won" or rng.random() > 0.22 else None,
                    "transaction_fee_per_unit": tx_fee if context.outcome == "won" or rng.random() > 0.35 else None,
                    "discount_pct": round(stage_discount, 2),
                    "contract_length_months": context.contract_length_months if context.outcome == "won" or version > 1 else maybe_null(rng, context.contract_length_months, 0.45),
                    "pricing_notes": None if context.outcome == "won" and version == snapshot_count else maybe_null(rng, "commercial review in progress", 0.72),
                }
            )
            price_snapshot_id += 1
            context.total_quote_amount = tcv

        if snapshot_count == 0:
            context.total_quote_amount = None

        opportunity_rows.append(
            {
                "opportunity_id": context.opportunity_id,
                "opportunity_external_id": context.opportunity_external_id,
                "account_id": context.account.account_id,
                "opportunity_name": f"{context.account.account_name} {context.lifecycle_type.replace('_', ' ').title()}",
                "stage_name": context.stage_name,
                "outcome": context.outcome,
                "lifecycle_type": context.lifecycle_type,
                "segment": context.account.segment,
                "sales_region": context.account.sales_region,
                "close_date": context.close_date,
                "created_date": context.created_date,
                "expected_start_date": context.expected_start_date if context.outcome == "won" or rng.random() > 0.22 else None,
                "contract_length_months": context.contract_length_months,
                "currency_code": "USD",
                "estimated_users": context.estimated_users,
                "annual_transaction_estimate": context.annual_transactions,
                "implementation_complexity": context.implementation_complexity,
                "support_tier_requested": context.support_tier,
                "competitor_pressure_score": context.competitor_pressure_score,
                "total_quote_amount": context.total_quote_amount,
            }
        )

        captured_competitors = context.competitor_ids[:]
        if context.outcome == "lost" and rng.random() < 0.18 and captured_competitors:
            captured_competitors = captured_competitors[: max(1, len(captured_competitors) - 1)]
        for position, competitor_id in enumerate(captured_competitors):
            opportunity_competitor_rows.append(
                {
                    "opportunity_competitor_id": opportunity_competitor_id,
                    "opportunity_id": context.opportunity_id,
                    "competitor_id": competitor_id,
                    "is_primary_competitor": position == 0,
                    "perceived_strength": weighted_choice(rng, (("low", 0.18), ("medium", 0.44), ("high", 0.38))),
                    "price_positioning": weighted_choice(rng, (("lower", 0.34), ("similar", 0.40), ("higher", 0.18), ("unknown", 0.08))),
                    "capture_notes": None if context.outcome == "lost" and rng.random() < 0.42 else maybe_null(rng, "Competitive overlap in control tower workflows", 0.72),
                }
            )
            opportunity_competitor_id += 1

        primary_loss_reason = None
        primary_win_reason = None
        loss_reason_detail = None
        decision_notes = None
        if context.outcome == "won":
            primary_win_reason = WIN_REASONS[context.opportunity_id % len(WIN_REASONS)]
            decision_notes = maybe_null(rng, "Business case approved with global operations and IT alignment", 0.34)
            champion_strength = weighted_choice(rng, (("strong", 0.66), ("mixed", 0.26), ("weak", 0.03), ("unknown", 0.05)))
            competitor_capture_completeness = weighted_choice(rng, (("high", 0.62), ("medium", 0.30), ("low", 0.08)))
        else:
            reason_weights = {
                "price": 1.4 + (1.8 if (context.final_discount_pct or 0) > 13 else 0.0) + (1.0 if context.budget_strain > 0.004 else 0.0),
                "competitor": 1.0 + (1.8 if context.competitor_pressure_score > 0.55 and captured_competitors else 0.2),
                "no_decision": 1.0 + (0.7 if context.lifecycle_type == "net_new" else 0.1),
                "budget": 1.0 + (1.4 if context.budget_strain > 0.006 else 0.0),
                "product_gap": 0.8 + (0.6 if 9 not in context.selected_products and context.account.segment in {"enterprise", "strategic"} else 0.0),
                "timing": 1.0 + (0.5 if context.lifecycle_type == "expansion" else 0.0),
                "procurement_legal_friction": 0.9 + (0.8 if context.account.segment in {"enterprise", "strategic"} else 0.0),
                "weak_champion_internal_politics": 0.9 + (0.7 if context.lifecycle_type == "net_new" else 0.1),
            }
            reason = weighted_choice(rng, tuple(reason_weights.items()))
            primary_loss_reason = None if rng.random() < 0.14 else reason
            loss_reason_detail = maybe_null(
                rng,
                {
                    "price": "pricing came in above internal threshold after procurement review",
                    "competitor": "incumbent competitor kept the global trade team aligned",
                    "no_decision": "project paused after steering committee could not commit",
                    "budget": "budget shifted to warehouse modernization workstream",
                    "product_gap": "needed deeper compliance edge cases for certain corridors",
                    "timing": "timeline slipped and rollout moved into next planning cycle",
                    "procurement_legal_friction": "legal and procurement redlines stalled final approval",
                    "weak_champion_internal_politics": "initial sponsor changed roles and support faded",
                }[reason],
                0.35,
            )
            decision_notes = maybe_null(rng, "late-stage decision path remained fuzzy", 0.68)
            champion_strength = weighted_choice(rng, (("strong", 0.10), ("mixed", 0.32), ("weak", 0.38), ("unknown", 0.20)))
            competitor_capture_completeness = weighted_choice(rng, (("high", 0.18), ("medium", 0.34), ("low", 0.48)))

        completeness = (
            0.84 + rng.uniform(0.03, 0.13)
            if context.outcome == "won"
            else 0.36 + rng.uniform(0.00, 0.26) - (0.08 if snapshot_count == 0 else 0.0) - (0.06 if primary_loss_reason is None else 0.0)
        )
        completeness = round(clamp(completeness, 0.12, 0.99), 2)

        win_loss_rows.append(
            {
                "opportunity_id": context.opportunity_id,
                "outcome": context.outcome,
                "primary_loss_reason": primary_loss_reason,
                "primary_win_reason": primary_win_reason,
                "loss_reason_detail": loss_reason_detail,
                "decision_process_notes": decision_notes,
                "champion_strength": champion_strength,
                "procurement_friction_flag": None if context.outcome == "won" and rng.random() < 0.70 else context.account.segment in {"enterprise", "strategic"} and rng.random() < 0.42,
                "competitor_capture_completeness": competitor_capture_completeness,
                "record_completeness_score": completeness,
            }
        )

        has_contract = context.outcome == "won" and rng.random() > 0.03
        if has_contract:
            contract_start = context.expected_start_date or (context.close_date + timedelta(days=30))
            contract_end = add_months(contract_start, context.contract_length_months or 12) - timedelta(days=1)
            contract_rows.append(
                {
                    "contract_id": contract_id,
                    "contract_external_id": f"CTR-{contract_id:05d}",
                    "opportunity_id": context.opportunity_id,
                    "account_id": context.account.account_id,
                    "contract_status": "active" if contract_end >= date(2025, 12, 1) else "expired",
                    "signature_date": context.close_date + timedelta(days=rng.randint(1, 18)),
                    "start_date": contract_start,
                    "end_date": contract_end,
                    "auto_renewal": rng.random() < (0.68 if context.lifecycle_type == "renewal" else 0.34),
                    "renewal_notice_days": rng.choice((30, 60, 90, 120)),
                    "billing_frequency": weighted_choice(rng, (("annual", 0.72), ("quarterly", 0.18), ("monthly", 0.06), ("upfront", 0.04))),
                    "currency_code": "USD",
                }
            )

            custom_terms_probability = {
                "smb": 0.24,
                "mid_market": 0.42,
                "enterprise": 0.74,
                "strategic": 0.88,
            }[context.account.segment]
            custom_terms_probability += 0.05 if context.implementation_complexity == "high" else 0.0
            custom_terms_probability = clamp(custom_terms_probability, 0.0, 0.95)
            custom_terms = rng.random() < custom_terms_probability
            annual_subscription_fee = round(context.recurring_subscription_base * (1 - (context.final_discount_pct or 0) / 100), 2)
            years = max(1, round((context.contract_length_months or 12) / 12))
            for sequence in range(1, years + 1):
                escalator = 0.0 if sequence == 1 else round(clamp(rng.uniform(2.0, 5.0) + (0.5 if custom_terms else 0.0), 0.0, 8.0), 2)
                renewal_uplift = round(clamp(rng.uniform(3.0, 7.5) + (0.5 if custom_terms else 0.0), 0.0, 10.0), 2)
                support_fee = round(support_fee_after_discount * ((1 + escalator / 100) ** max(sequence - 1, 0)), 2)
                term_subscription_fee = round(annual_subscription_fee * ((1 + escalator / 100) ** max(sequence - 1, 0)), 2)
                if sequence == 1 and years >= 3:
                    ramp_discount = round(clamp((context.final_discount_pct or 0) - rng.uniform(1.5, 3.2), 0.0, 24.0), 2)
                elif sequence == 1 and years == 2:
                    ramp_discount = round(max((context.final_discount_pct or 0) / 4, 0.0), 2)
                else:
                    ramp_discount = 0.0
                effective_start = add_months(contract_start, (sequence - 1) * 12)
                effective_end = add_months(effective_start, 12) - timedelta(days=1)
                contract_term_rows.append(
                    {
                        "contract_term_id": contract_term_id,
                        "contract_id": contract_id,
                        "term_sequence": sequence,
                        "effective_start_date": effective_start,
                        "effective_end_date": effective_end,
                        "term_length_months": 12,
                        "payment_terms_days": (
                            weighted_choice(rng, ((30, 0.42), (45, 0.22), (60, 0.22), (90, 0.14)))
                            if custom_terms
                            else weighted_choice(rng, ((30, 0.94), (45, 0.05), (60, 0.01)))
                        ),
                        "overage_policy_type": (
                            weighted_choice(rng, (("hard_cap", 0.12), ("per_unit_overage", 0.30), ("tiered_overage", 0.36), ("true_up", 0.22)))
                            if custom_terms and context.has_transactional_component
                            else weighted_choice(rng, (("none", 0.82), ("per_unit_overage", 0.18)))
                            if context.has_transactional_component
                            else "none"
                        ),
                        "volume_commitment_type": (
                            weighted_choice(rng, (("soft_commit", 0.24), ("hard_commit", 0.42), ("ramp_commit", 0.34 if years >= 2 else 0.0)))
                            if custom_terms and context.has_transactional_component
                            else weighted_choice(rng, (("none", 0.72), ("soft_commit", 0.28)))
                            if context.has_transactional_component
                            else "none"
                        ),
                        "annual_subscription_fee": term_subscription_fee,
                        "implementation_fee": implementation_fee_after_discount if sequence == 1 else 0.0,
                        "support_tier": context.support_tier,
                        "support_fee": support_fee,
                        "transaction_fee_per_unit": round((context.transaction_fee_per_unit_base or 0.0) * ((1 + escalator / 100) ** max(sequence - 1, 0)), 5) if context.transaction_fee_per_unit_base else None,
                        "committed_transaction_volume": int((context.committed_transaction_volume or 0) * (1 + 0.04 * (sequence - 1))) if context.committed_transaction_volume else None,
                        "ramp_discount_pct": ramp_discount,
                        "renewal_uplift_pct": renewal_uplift,
                        "price_escalator_pct": escalator,
                        "termination_for_convenience_flag": custom_terms and rng.random() < (0.40 if context.account.segment in {"enterprise", "strategic"} else 0.08),
                        "price_hold_months": weighted_choice(rng, ((0, 0.36), (3, 0.18), (6, 0.28), (12, 0.18))) if custom_terms else weighted_choice(rng, ((0, 0.90), (3, 0.10))),
                        "service_level_notes": None if not custom_terms or rng.random() < 0.28 else "Custom onboarding and SLA language applied for rollout phases",
                    }
                )
                contract_term_id += 1

            metric_period_start = contract_start
            product_ids_for_usage = [product_id for product_id in non_service_product_ids if PRODUCT_PROFILES[product_id].pricing_model != "support"][:2]
            for product_id in product_ids_for_usage:
                metric_name = "processed_transactions" if PRODUCT_PROFILES[product_id].pricing_model == "transactional" else "active_users"
                metric_unit = "transactions" if metric_name == "processed_transactions" else "users"
                base_value = (
                    (context.committed_transaction_volume or max(context.annual_transactions or 0, 1)) / 12
                    if metric_name == "processed_transactions"
                    else max((context.estimated_users or 0) * 0.84, 1)
                )
                for month_offset in range(3):
                    period_start = add_months(metric_period_start, month_offset)
                    period_end = add_months(period_start, 1) - timedelta(days=1)
                    usage_metric_rows.append(
                        {
                            "usage_metric_id": usage_metric_id,
                            "account_id": context.account.account_id,
                            "contract_id": contract_id,
                            "product_id": product_id,
                            "metric_period_start": period_start,
                            "metric_period_end": period_end,
                            "metric_name": metric_name,
                            "metric_value": round(base_value * rng.uniform(0.88, 1.12), 2),
                            "metric_unit": metric_unit,
                            "data_source": "synthetic_usage_feed",
                        }
                    )
                    usage_metric_id += 1

            contract_id += 1

    manifest = {
        "dataset_version": config.dataset_version,
        "generation_seed": config.seed,
        "account_count": config.account_count,
        "target_win_rate": config.target_win_rate,
    }

    return GeneratedDataset(
        tables={
            "accounts": account_rows,
            "products": build_products(),
            "opportunities": opportunity_rows,
            "opportunity_line_items": line_item_rows,
            "competitors": build_competitors(),
            "opportunity_competitors": opportunity_competitor_rows,
            "price_snapshots": price_snapshot_rows,
            "contracts": contract_rows,
            "contract_terms": contract_term_rows,
            "win_loss_details": win_loss_rows,
            "usage_metrics": usage_metric_rows,
        },
        manifest=manifest,
    )


def generate_candidate_dataset(config: GenerationConfig | None = None) -> GeneratedDataset:
    return build_dataset(config or GenerationConfig())


def default_candidate_directory(project_root: Path | None = None) -> Path:
    root = project_root or Path(__file__).resolve().parents[3]
    return root / "data" / "candidate"
