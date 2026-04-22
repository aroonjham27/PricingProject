# Module 6 Commercial Recommendation Layer

Module 6 sits directly on top of Module 4.

- Module 4 produces benchmark facts: comparable deals, price bands, win-rate association, term benchmarks, and reliability.
- Module 6 turns those facts into a decision-ready commercial recommendation package with explicit posture, guardrails, term recommendations, negotiation levers, scenario comparisons, and escalation guidance.

## How Module 6 Differs From Module 4

Module 4 answers:

- what do historical analogs support?
- what are the benchmark floor, target, and ceiling bands?
- how strong is the benchmark evidence?

Module 6 answers:

- what should we actually recommend now?
- which pricing posture is being applied?
- which term package should go with the recommendation?
- what levers could move the deal?
- when should the recommendation be escalated instead of trusted directly?

## Reuse Strategy

Module 6 composes `PricingRecommendationService` from Module 4 and does not rebuild benchmark logic.

It reuses:

- `generate_pricing_recommendation` for benchmark facts
- Module 4 reliability directly as the benchmark-strength signal
- Module 4 term summaries and price bands as the factual baseline for the final recommendation

## Request Contract

`CommercialRecommendationRequest` includes:

- `deal_request`
- `pricing_posture`
- optional `scenario_variants`
- optional `policy_config`
- optional `constraints`

Supported constraints include:

- fixed contract term
- fixed support tier
- fixed implementation scope
- preserved bundle shape
- optional maximum total contract value

## Pricing Posture Rules

Three postures are supported:

- `conservative_win_oriented`
- `balanced`
- `value_maximizing`

Posture rules are deterministic and benchmark-bound:

- conservative shifts the recommendation toward the lower half of the benchmark band
- balanced stays at the benchmark target unless reliability weakens, in which case it softens modestly
- value-maximizing shifts upward toward the ceiling when reliability is strong, but is pulled back when reliability weakens

The recommendation never leaves the benchmark floor/ceiling range unless a user constraint explicitly conflicts, and such conflicts are flagged.

## Guardrails

Guardrails are explicit and inspectable:

- recommendation is clamped inside benchmark floor/ceiling
- low reliability triggers caution or escalation
- insufficient benchmark support prevents a strong recommendation posture
- wide benchmark bands are flagged as lower practical precision
- unusually large implementation-fee share is flagged
- thin term support is flagged
- user price caps below benchmark floor are flagged for review

## Term Recommendation Logic

Structured term guidance is derived from Module 4 contract-term benchmarks:

- recommended contract length
- recommended support tier
- implementation-fee guidance
- price-hold months
- overage policy
- volume commitment style
- renewal uplift guidance where available

If term support is thin, confidence is marked as `weak` and the notes explain that the output is directional.

## Negotiation Levers

Module 6 returns structured levers rather than free-form prose.

Examples:

- longer term commitment
- higher committed volume
- support tier adjustment
- implementation scope adjustment
- bundle expansion
- payment terms adjustment

Each lever includes:

- lever type
- expected price effect
- benchmark basis
- rationale
- whether the lever is blocked by a request constraint

## Escalation Guidance

Escalation is triggered when:

- benchmark status is insufficient
- reliability tier is below configured threshold
- reliability score is below configured threshold
- guardrails produce caution/review findings
- approval threshold is exceeded

The output separates:

- benchmark facts
- recommendation choice
- posture result
- guardrail findings
- term recommendation
- negotiation levers
- scenario comparisons
- reliability
- escalation guidance

## Caveats

- Module 6 is deterministic and policy-driven, not an optimizer loop
- it does not produce legal contract language
- it does not parse natural language
- it weakens assertiveness when evidence weakens, but it does not invent certainty where benchmarks are thin
