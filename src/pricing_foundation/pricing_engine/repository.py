from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

from pricing_foundation.semantic import default_database_path


@dataclass(frozen=True)
class PricingInputRecord:
    opportunity_id: int
    opportunity_external_id: str
    account_name: str
    segment: str
    sales_region: str
    customer_lifecycle_type: str
    outcome: str
    win_flag: bool
    loss_flag: bool
    term_months: int | None
    estimated_users: int | None
    annual_transaction_estimate: int | None
    implementation_complexity: str | None
    support_tier_requested: str | None
    primary_product_family: str | None
    bundle_flag: bool
    competitor_present_flag: bool
    competitor_count: int | None
    primary_competitor_name: str | None
    total_contract_value: float | None
    annual_recurring_revenue: float | None
    annualized_contract_value: float | None
    implementation_fee: float | None
    transaction_fee_per_unit: float | None
    effective_discount_pct: float | None
    price_per_user: float | None
    price_per_1000_transactions: float | None
    custom_terms_flag: bool | None
    mature_pricing_flag: bool
    pricing_detail_completeness_pct: float | None
    term_detail_completeness_pct: float | None
    data_reliability_tier: str | None
    pricing_benchmark_ready_flag: bool


@dataclass(frozen=True)
class ContractTermRecord:
    contract_id: int
    opportunity_id: int
    account_name: str
    segment: str
    sales_region: str
    customer_lifecycle_type: str
    contract_duration_months: int | None
    first_term_payment_terms_days: int | None
    first_term_overage_policy_type: str | None
    first_term_volume_commitment_type: str | None
    first_term_support_tier: str | None
    total_implementation_fee: float | None
    modeled_total_contract_value: float | None
    annualized_contract_value: float | None
    avg_renewal_uplift_pct: float | None
    avg_payment_terms_days: float | None
    max_price_hold_months: int | None
    transaction_component_flag: bool | None
    custom_terms_flag: bool | None
    termination_for_convenience_flag: bool | None
    term_detail_completeness_pct: float | None
    term_data_reliability_tier: str | None


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)


class SemanticPricingRepository:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or default_database_path()

    def _query_rows(self, sql: str) -> list[dict[str, Any]]:
        connection = duckdb.connect(str(self.db_path))
        try:
            cursor = connection.execute(sql)
            columns = [description[0] for description in cursor.description]
            return [dict(zip(columns, row, strict=False)) for row in cursor.fetchall()]
        finally:
            connection.close()

    def load_pricing_inputs(self) -> list[PricingInputRecord]:
        rows = self._query_rows(
            """
            SELECT
                opportunity_id,
                opportunity_external_id,
                account_name,
                segment,
                sales_region,
                customer_lifecycle_type,
                outcome,
                win_flag,
                loss_flag,
                term_months,
                estimated_users,
                annual_transaction_estimate,
                implementation_complexity,
                support_tier_requested,
                primary_product_family,
                bundle_flag,
                competitor_present_flag,
                competitor_count,
                primary_competitor_name,
                total_contract_value,
                annual_recurring_revenue,
                annualized_contract_value,
                implementation_fee,
                transaction_fee_per_unit,
                effective_discount_pct,
                price_per_user,
                price_per_1000_transactions,
                custom_terms_flag,
                mature_pricing_flag,
                pricing_detail_completeness_pct,
                term_detail_completeness_pct,
                data_reliability_tier,
                pricing_benchmark_ready_flag
            FROM semantic.vw_pricing_inputs
            """
        )
        return [
            PricingInputRecord(
                opportunity_id=int(row["opportunity_id"]),
                opportunity_external_id=row["opportunity_external_id"],
                account_name=row["account_name"],
                segment=row["segment"],
                sales_region=row["sales_region"],
                customer_lifecycle_type=row["customer_lifecycle_type"],
                outcome=row["outcome"],
                win_flag=bool(row["win_flag"]),
                loss_flag=bool(row["loss_flag"]),
                term_months=int(row["term_months"]) if row["term_months"] is not None else None,
                estimated_users=int(row["estimated_users"]) if row["estimated_users"] is not None else None,
                annual_transaction_estimate=int(row["annual_transaction_estimate"])
                if row["annual_transaction_estimate"] is not None
                else None,
                implementation_complexity=row["implementation_complexity"],
                support_tier_requested=row["support_tier_requested"],
                primary_product_family=row["primary_product_family"],
                bundle_flag=bool(row["bundle_flag"]),
                competitor_present_flag=bool(row["competitor_present_flag"]),
                competitor_count=int(row["competitor_count"]) if row["competitor_count"] is not None else None,
                primary_competitor_name=row["primary_competitor_name"],
                total_contract_value=_to_float(row["total_contract_value"]),
                annual_recurring_revenue=_to_float(row["annual_recurring_revenue"]),
                annualized_contract_value=_to_float(row["annualized_contract_value"]),
                implementation_fee=_to_float(row["implementation_fee"]),
                transaction_fee_per_unit=_to_float(row["transaction_fee_per_unit"]),
                effective_discount_pct=_to_float(row["effective_discount_pct"]),
                price_per_user=_to_float(row["price_per_user"]),
                price_per_1000_transactions=_to_float(row["price_per_1000_transactions"]),
                custom_terms_flag=row["custom_terms_flag"],
                mature_pricing_flag=bool(row["mature_pricing_flag"]),
                pricing_detail_completeness_pct=_to_float(row["pricing_detail_completeness_pct"]),
                term_detail_completeness_pct=_to_float(row["term_detail_completeness_pct"]),
                data_reliability_tier=row["data_reliability_tier"],
                pricing_benchmark_ready_flag=bool(row["pricing_benchmark_ready_flag"]),
            )
            for row in rows
        ]

    def load_contract_terms(self) -> list[ContractTermRecord]:
        rows = self._query_rows(
            """
            SELECT
                contract_id,
                opportunity_id,
                account_name,
                segment,
                sales_region,
                customer_lifecycle_type,
                contract_duration_months,
                first_term_payment_terms_days,
                first_term_overage_policy_type,
                first_term_volume_commitment_type,
                first_term_support_tier,
                total_implementation_fee,
                modeled_total_contract_value,
                annualized_contract_value,
                avg_renewal_uplift_pct,
                avg_payment_terms_days,
                max_price_hold_months,
                transaction_component_flag,
                custom_terms_flag,
                termination_for_convenience_flag,
                term_detail_completeness_pct,
                term_data_reliability_tier
            FROM semantic.vw_contract_terms_summary
            """
        )
        return [
            ContractTermRecord(
                contract_id=int(row["contract_id"]),
                opportunity_id=int(row["opportunity_id"]),
                account_name=row["account_name"],
                segment=row["segment"],
                sales_region=row["sales_region"],
                customer_lifecycle_type=row["customer_lifecycle_type"],
                contract_duration_months=int(row["contract_duration_months"])
                if row["contract_duration_months"] is not None
                else None,
                first_term_payment_terms_days=int(row["first_term_payment_terms_days"])
                if row["first_term_payment_terms_days"] is not None
                else None,
                first_term_overage_policy_type=row["first_term_overage_policy_type"],
                first_term_volume_commitment_type=row["first_term_volume_commitment_type"],
                first_term_support_tier=row["first_term_support_tier"],
                total_implementation_fee=_to_float(row["total_implementation_fee"]),
                modeled_total_contract_value=_to_float(row["modeled_total_contract_value"]),
                annualized_contract_value=_to_float(row["annualized_contract_value"]),
                avg_renewal_uplift_pct=_to_float(row["avg_renewal_uplift_pct"]),
                avg_payment_terms_days=_to_float(row["avg_payment_terms_days"]),
                max_price_hold_months=int(row["max_price_hold_months"]) if row["max_price_hold_months"] is not None else None,
                transaction_component_flag=row["transaction_component_flag"],
                custom_terms_flag=row["custom_terms_flag"],
                termination_for_convenience_flag=row["termination_for_convenience_flag"],
                term_detail_completeness_pct=_to_float(row["term_detail_completeness_pct"]),
                term_data_reliability_tier=row["term_data_reliability_tier"],
            )
            for row in rows
        ]
