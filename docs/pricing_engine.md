# Module 4 Pricing Engine

This module adds a deterministic pricing benchmark and recommendation engine on top of the governed semantic layer. It is not an agent, does not parse natural language, and does not use unrestricted SQL over raw tables.

## Architecture

### 1. Core deterministic logic

Pure functions in `src/pricing_foundation/pricing_engine/logic.py` handle:

- request validation
- comparable-deal scoring
- weighted benchmark aggregation
- floor / target / ceiling calculation
- historical win-rate association
- contract-term summarization
- recommendation reliability scoring

### 2. Domain service layer

`PricingRecommendationService` in `service.py` composes the core logic into business operations:

- `get_comparable_deals`
- `compute_price_bands`
- `analyze_win_rate_sensitivity`
- `summarize_contract_term_benchmarks`
- `generate_pricing_recommendation`

### 3. Tool-ready interface layer

Typed request/response contracts in `contracts.py` define the clean external surface. These are suitable for later tool wrapping without exposing internal helpers.

## Semantic Views Used

The engine uses governed views only:

- `semantic.vw_pricing_inputs`
  Used for comparable matching, benchmark price signals, and historical win/loss association
- `semantic.vw_contract_terms_summary`
  Used for contract-term benchmarks among relevant signed analogs

No raw-table joins are required by the engine.

## Request Contract

`PricingRecommendationRequest` requires:

- `customer_segment`
- `region`
- `lifecycle_type`
- `contract_length_months`
- `product_bundle`
- `support_tier`
- `implementation_complexity`

At least one scale driver is also required:

- `user_count`
- `annual_transactions`

Optional:

- `competitor_present`
- `competitor_name`
- `product_family`
- `requested_comparable_count`

Validation rules:

- contract length must be between 6 and 120 months
- `user_count` and `annual_transactions` must be positive when supplied
- at least one scale driver must be present
- `competitor_name` cannot be supplied if `competitor_present` is explicitly false

If critical inputs are missing, the service returns `insufficient_input` with reasons instead of fabricating a recommendation.

## Comparable-Deal Strategy

Comparable selection is deterministic and lifecycle-aware.

### Pricing comparables

Source: `semantic.vw_pricing_inputs`

Eligibility:

- won deals only
- `pricing_benchmark_ready_flag = true`
- non-null `total_contract_value`
- non-null `annualized_contract_value`

### Historical win-rate sensitivity cohort

Source: `semantic.vw_pricing_inputs`

Eligibility:

- mature-pricing deals across both won and lost outcomes
- non-null `total_contract_value`
- non-null `annualized_contract_value`

### Match weighting

The match score uses weighted exact-match and proximity logic:

- lifecycle: 24
- segment: 18
- region: 10
- bundle: 10
- support tier: 8
- implementation complexity: 8
- contract term proximity: 8
- user-count proximity: 12 when supplied
- annual-transaction proximity: 12 when supplied
- product family: 5 when supplied
- competitor presence: 4 when supplied
- competitor name: 3 when supplied

Lifecycle exact matches are preferred. If the exact lifecycle pool is too thin, the engine broadens deterministically and reduces reliability.

## Floor / Target / Ceiling Logic

The engine prices annualized value first, then converts it to total contract value using the requested term.

Signals blended when available:

1. direct annualized comparable value from `annualized_contract_value`
2. user-scaled benchmark from `price_per_user * requested_user_count`
3. transaction-scaled benchmark from `price_per_1000_transactions * requested_transactions / 1000`

Quantile anchors:

- floor: weighted p25
- target: weighted p55
- ceiling: weighted p75

Implementation fee is benchmarked separately from comparable implementation-fee observations and added to the recurring-value recommendation.

This keeps the target grounded in actual analog distributions rather than forcing it to equal a simple median.

## Win-Rate Association Logic

The engine does not claim causal proof. It reports historical association only.

Process:

1. build a mature-pricing cohort, preferring exact lifecycle matches
2. take the floor, target, and ceiling annualized prices from the current recommendation
3. find historical analogs within a deterministic annualized-price band around each position
4. compute observed win rate and average discount in each band

If the tight band is too thin, the engine widens it deterministically and notes that in the response.

## Contract-Term Summary Logic

Contract term guidance is based on `semantic.vw_contract_terms_summary` for comparable signed deals only.

The summary includes:

- common contract lengths
- common support tiers
- common overage-policy types
- common volume-commitment types
- custom-terms prevalence
- median payment terms
- average renewal uplift
- average price-hold months
- implementation-fee benchmark bands

If the comparable contract set is too thin, term guidance is returned as insufficient or explicitly directional.

## Reliability Scoring

The business reliability score is not a statistical confidence interval. It is a deterministic benchmark-strength assessment using:

- comparable count
- average comparable match score
- pricing-field completeness of comparable deals
- lifecycle exact-match share
- bundle exact-match share
- request completeness
- contract-term benchmark support

The score maps to tiers:

- `high`
- `medium`
- `low`
- `insufficient`

## Important Caveats

- recommendations are benchmark-guided, not optimization proofs
- incomplete lost-deal data affects reliability and win-rate association strength
- high renewal retention or other domain patterns are surfaced from the governed benchmark data rather than hard-coded as universal truths
- thin comparable sets return lower reliability or structured insufficiency instead of invented precision
