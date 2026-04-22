# Module 8: Multi-Hop Evidence Mode

Module 8 adds a bounded multi-hop evidence workflow on top of Module 6. It does not replace the direct benchmark path. Instead, it activates only when direct analog reliability is weak enough to justify broader synthesis, or when the user explicitly requests a more exploratory pricing pass.

## Trigger Rules

- `auto_trigger`
  - reliability tier is `low`
  - reliability score is `< 60`
- `suggest_only`
  - reliability score is `>= 60` and `< 80`
  - multi-hop is surfaced as an option but is not auto-run
- `inactive`
  - reliability score is `>= 80`
  - multi-hop is neither auto-run nor suggested
- `explicit_run`
  - `creative_pricing_requested=true` or `multi_hop_override_requested=true`
  - this can run even when reliability is strong, but the result should be interpreted as exploratory

## How Evidence Is Built

The deterministic layer constructs bounded evidence before any LLM synthesis step:

1. Analyze evidence gaps from the baseline recommendation:
   - direct comparable depth
   - match strength
   - lifecycle cohort depth
   - pricing completeness
   - term support
   - win-rate signal consistency
2. Construct component benchmarks for:
   - lifecycle
   - segment
   - region
   - product family
   - bundle
   - support tier
   - implementation complexity
   - nearby term length
   - nearby user scale
   - nearby transaction scale
3. Build connected evidence paths:
   - `core_fit`
   - `scale_fit`
   - `product_fit`
   - `term_fit`
4. Filter out weak paths:
   - low composite score
   - excessive contradiction penalties

Only the strongest connected paths are sent to the LLM.

## Recommendation Modes

- `direct_analog`
  - the standard baseline remained in control and multi-hop did not run
- `hybrid_component`
  - component evidence was constructed, but synthesis was rejected or fell back to baseline
- `multi_hop_inferred`
  - bounded synthesis was accepted after deterministic validation

## Deterministic Validation

Accepted multi-hop output must:

- remain inside deterministic benchmark bounds
- respect hard user constraints
- preserve escalation and approval signals
- cite only supported evidence path ids
- include an uncertainty summary
- stay within the broader connected-evidence envelope

If any of those checks fail, the system falls back to the Module 6 baseline.

## Offline vs Live

- default automated tests use stub or fake synthesis providers
- real creative execution is available through the live OpenRouter path
- live execution is opt-in and not part of the default test path

## Live Run

With a configured local `.env`, run:

```powershell
py -3 scripts\run_multi_hop_recommendation_live.py --scenario smb_creative
```

You can also force a structured request file through the live path:

```powershell
py -3 scripts\run_multi_hop_recommendation_live.py --request-file path\to\request.json --creative
```

## Caveats

- multi-hop evidence widens explanation, not pricing authority
- escalation should not weaken merely because the synthesis is articulate
- accepted multi-hop output should be treated as more inferential than a strong direct-analog recommendation
