# Schema Reference

The analytical base layer is stored in the `core` schema. These are normalized source-of-truth tables intended to feed later governed semantic views.

## Design Principles

- Use base tables to capture stable entities and transactional facts.
- Avoid denormalized reporting tables in this layer.
- Preserve support for incomplete and messy loss data without forcing fake completeness.
- Separate contract header data from term economics so pricing analysis can reason about year-by-year structures.

## Tables

### `core.accounts`

Customer master data for buyers and current customers. This is the anchor for account segmentation, geography, and parent-child relationships.

Key uses:

- segment and region rollups for visualization
- account-level contract and usage joins
- parent-child customer hierarchy analysis

### `core.products`

Product catalog used across opportunity selections, contracts, and usage. Includes product family, pricing model, and bundle flag.

Key uses:

- bundle and product mix analysis
- price driver comparisons by product family
- future semantic product dimensions

### `core.opportunities`

Opportunity header grain. Stores the commercial context for pipeline and historical deals, including lifecycle type, forecasted commercial drivers, and outcome.

Key uses:

- win/loss analysis
- pricing recommendation inputs
- segment, region, and lifecycle slicing

### `core.opportunity_line_items`

Opportunity-product selections at the line level. Supports multi-product deals, implementation charges, transaction components, and discounts without duplicating the opportunity header.

Key uses:

- bundle composition analysis
- line-level quote economics
- product-driven pricing modeling

### `core.competitors`

Reference list of competitors used in competitive deal analysis.

Key uses:

- cleaner future semantic mappings
- competitive intensity analysis
- competitor-specific loss and pricing pressure reporting

### `core.opportunity_competitors`

Bridge table between opportunities and competitors. Supports many-to-many capture with optional signal quality such as primary competitor flag and perceived strength.

Key uses:

- competitive overlap analysis
- competitor-driven loss analysis
- messy but structured competitor capture

### `core.price_snapshots`

Versioned opportunity-level pricing snapshots across a deal lifecycle. Tracks quote evolution without needing a full CPQ event model in this module.

Key uses:

- discount trend analysis
- negotiation stage comparisons
- target/floor/ceiling model training features later on

### `core.contracts`

Signed or drafted contract headers tied back to the originating opportunity and account.

Key uses:

- contract conversion analysis from won opportunities
- current customer contract inventory
- contract lifecycle reporting

### `core.contract_terms`

Commercial term schedule for a contract, including annual subscription economics, implementation fee, support fee, transaction price, committed volume, escalators, and policy structure such as payment timing, overage handling, renewal uplift, termination flexibility, and price-hold periods.

Key uses:

- multi-year term effect analysis
- year-over-year price ramp modeling
- contract policy and renewal structure analysis
- realistic pricing engine inputs later on

### `core.win_loss_details`

Outcome detail table keyed one-to-one to opportunities. Supports structured outcome metadata while allowing intentionally incomplete loss capture.

Key uses:

- loss reason analysis
- data quality scoring by outcome
- future pricing recommendation exclusions and weighting

### `core.usage_metrics`

Observed account or contract usage facts by period and product. Supports pricing driver analysis such as realized transaction volume and active user trends.

Key uses:

- price-per-transaction analysis
- renewal and expansion modeling
- usage to entitlement comparisons later on

## Why These Are Base Tables Instead of Semantic Views

- These tables preserve transactional grain and messy source behavior.
- Future visualization views can simplify naming and expose governed metrics.
- Future pricing views can derive features such as blended price per user, annualized value, discount curves, and loss-rate benchmarks without changing the base data contract.
