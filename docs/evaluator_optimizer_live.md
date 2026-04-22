# Module 7.5 Live OpenRouter Execution

Module 7.5 adds a real OpenRouter-backed provider on top of the existing Module 7 evaluator-optimizer framework.

This layer does not replace deterministic pricing logic. It uses the Module 6 baseline recommendation as the source of truth, calls OpenRouter to evaluate and optionally refine that package, and then relies on deterministic validation before anything is accepted.

## Configuration

Populate a local `.env` file with:

- `OPENROUTER_API_KEY`
- `OPENROUTER_BASE_URL`
- `OPENROUTER_MODEL`
- `LLM_TIMEOUT_SECONDS`
- `LLM_MAX_RETRIES`

The non-secret template remains in `.env.example`.

Defaults:

- `OPENROUTER_BASE_URL=https://openrouter.ai/api/v1`
- `OPENROUTER_MODEL=z-ai/glm-5.1`
- `LLM_TIMEOUT_SECONDS=30`
- `LLM_MAX_RETRIES=2`

The config loader reads environment variables first and then falls back to the local `.env` file.

## OpenRouter Request Shape

The live provider uses OpenRouter's chat completions endpoint and sends:

- `model`
- `messages`
- `temperature`
- `response_format: {"type": "json_object"}`

The implementation follows the current OpenRouter GLM 5.1 page and linked request-parameter docs for the live request shape.

## Fallback Behavior

If the live provider:

- is missing required config,
- returns malformed JSON,
- returns an incomplete structured contract,
- proposes an out-of-bounds recommendation,
- weakens escalation improperly,
- or violates fixed constraints,

then the evaluator-optimizer loop keeps the deterministic baseline and records the fallback reason in the final trace.

## Human-Readable Output

`render_before_after_summary(...)` produces a compact reviewer-facing summary with:

1. Baseline recommendation
2. Final recommendation
3. Change summary

This is meant for live human review and later UI or agent exposure. It does not print hidden reasoning details.

## Running Live Module 7.5

Run the live CLI:

```powershell
py -3 scripts/run_evaluator_optimizer_live.py --scenario smb_balanced
```

Optional:

- `--request-file path/to/request.json`
- `--json`

The request file should be structured JSON, not natural language.

## Live Tests

Default test runs remain offline.

Opt-in live smoke test:

```powershell
py -3 -m pytest tests/test_evaluator_optimizer_live_openrouter.py --run-live-llm -p no:cacheprovider
```

Offline live-provider parser tests:

```powershell
py -3 -m pytest tests/test_evaluator_optimizer_live_provider.py -p no:cacheprovider
```

## Caveats

- Module 7.5 is a live provider-backed service layer, not a conversational pricing agent.
- It still requires structured inputs.
- Deterministic validation remains the final authority.
- Internal reasoning details are not shown in normal user-facing output.
