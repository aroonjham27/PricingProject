# Module 9: Pricing Agent Orchestration

## Purpose

Module 9 is the bounded pricing agent layer. It does not implement new pricing logic. Instead, it:

- normalizes structured or natural-language input into the existing pricing request contract
- refuses to infer missing critical commercial facts
- routes requests to the right existing module
- preserves deterministic guardrails, escalation, and fallback behavior
- returns a machine-readable result and a human-friendly summary

## How Module 9 Differs From Earlier Modules

- Module 6 creates the deterministic commercial recommendation package.
- Module 7.5 adds live evaluator-optimizer review on top of Module 6.
- Module 8 adds bounded multi-hop evidence synthesis when direct analog strength is weak or creative pricing is explicitly requested.
- Module 9 orchestrates those modules. It is the request-normalization and routing layer, not a replacement pricing engine.

## Request Handling

Module 9 accepts:

- a structured pricing request object
- a structured payload that can be normalized into the pricing request
- a natural-language pricing request

Critical commercial facts are not inferred if they are missing or ambiguous. For a full run, the agent requires:

- customer segment
- region
- lifecycle type
- contract length
- product bundle shape
- support tier
- implementation complexity
- at least one scale driver: annual transactions or user count

## Natural-Language Parsing

The default path is conservative and deterministic.

- keyword matching extracts supported enums such as segment, region, lifecycle, support tier, and implementation complexity
- regex extraction handles months, years, users, seats, and transaction counts
- explicit phrases trigger creative pricing, multi-hop override, and fixed constraints
- ambiguous facts remain missing

If critical fields are still missing after parsing, the agent returns structured missing-information guidance instead of bluffing.

## Routing Logic

1. If required fields are missing: `insufficient_input`
2. Otherwise, get the Module 6 baseline recommendation
3. Route to Module 8 when:
   - creative pricing or explicit multi-hop is requested
   - or reliability is low and score is below 60
4. Route to Module 7.5 when live optimization is explicitly requested and Module 8 is not the correct path
5. Otherwise, stay on the direct recommendation path

Multi-hop suggestion behavior:

- score below 60: auto-trigger
- score 60 to under 80: suggest only
- score 80 or above: no suggestion

## Final Output

The final agent result separates:

- normalized request
- typed routing decision and reasons
- missing-information guidance
- Module 6 baseline recommendation
- Module 7.5 evaluator-optimizer result when used
- Module 8 multi-hop result when used
- final accepted recommendation
- final recommendation mode label
- reliability and escalation snapshot
- multi-hop suggestion metadata
- trace notes

## Important Caveats

- Module 9 does not create pricing math outside the underlying modules.
- Missing critical facts remain missing.
- Multi-hop stays bounded and explicitly labeled.
- Escalation and caution are preserved across routing paths.
- The default automated path does not require live LLM access.
