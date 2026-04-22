# Module 7 Evaluator-Optimizer Framework

Module 7 adds an LLM-capable evaluator-optimizer layer on top of Module 6.

This module does not replace deterministic pricing logic. It starts from the Module 6 commercial recommendation package, lets a provider critique that package, optionally propose a refinement, validates the refinement against deterministic rules, and then either accepts the refined package or keeps the baseline.

## How Module 7 Differs From Module 6

- Module 6 produces the deterministic commercial recommendation package.
- Module 7 reviews that package and optionally refines it.
- Module 7 is allowed to improve recommendation framing, term-package coherence, negotiation-lever presentation, and decision readiness.
- Module 7 is not allowed to replace deterministic benchmark facts, pricing logic, or hard guardrails.

## Architecture

- `contracts.py`
  - Typed request and response contracts for evaluator input, evaluator output, optimizer output, validation results, provider metadata, and the final traceable run result.
- `providers.py`
  - Provider abstraction plus:
    - `FakeRecommendationLLMProvider` for default offline use
    - `StubRecommendationLLMProvider` for tests
    - `OpenRouterLiveReadyProvider` placeholder for Module 7.5
- `validation.py`
  - Deterministic validation that checks optimized candidates before they can be accepted.
- `service.py`
  - Orchestration that runs baseline -> evaluate -> maybe optimize -> validate -> accept or reject.
- `config.py`
  - Environment-based configuration loading for later OpenRouter wiring.

## Provider Abstraction

Module 7 depends on a small provider interface rather than a hard-coded API client:

- `evaluate(evaluator_input) -> EvaluatorOutput | object`
- `optimize(optimizer_input) -> OptimizerOutput | object`

For Module 7, tests use only fake or stub providers. Live OpenRouter execution is intentionally deferred to Module 7.5.

## Deterministic Guardrails

Optimized candidates are rejected if they:

- move the recommendation outside Module 6 benchmark floor/ceiling bounds
- violate fixed term or fixed support-tier constraints
- change implementation-fee guidance when implementation scope is fixed
- recommend bundle expansion when bundle shape is fixed
- soften escalation or approval requirements that already exist in the baseline
- omit required structured fields such as price or term package
- return malformed or incomplete contracts

The final accepted recommendation always preserves Module 6 benchmark facts as the baseline source of truth.

## Offline Testing

Normal local tests use fake or stub providers only.

- No API key is required.
- No live network call is required.
- No `.env` file is required.

This keeps the framework fully testable offline while preserving a clean seam for future live model integration.

## Configuration

Supported environment variables:

- `OPENROUTER_API_KEY`
- `OPENROUTER_BASE_URL`
- `OPENROUTER_MODEL`
- `LLM_TIMEOUT_SECONDS`
- `LLM_MAX_RETRIES`

Defaults:

- `OPENROUTER_BASE_URL=https://openrouter.ai/api/v1`
- `OPENROUTER_MODEL=z-ai/glm-5.1`
- `LLM_TIMEOUT_SECONDS=30`
- `LLM_MAX_RETRIES=2`

The example file is `.env.example`. Real secrets should go in a local `.env`, which is ignored by Git.

## What Module 7.5 Will Add

Module 7.5 can later add:

- a real OpenRouter client implementation
- structured prompt formatting for evaluator and optimizer calls
- response parsing for live JSON outputs
- retry and timeout behavior against the live model
- live-integration validation under real model variance

Module 7 intentionally stops short of those steps so the default build and test flow remains offline and deterministic.

## Demo

Run the offline demo:

```powershell
py -3 scripts/run_evaluator_optimizer_demo.py
```

The demo uses only fake or stub providers and prints a traceable evaluator-optimizer result payload.
