# Module 9.5 Lite Frontend Spec

## Task Summary

Build a lightweight frontend for `PricingProject` so the pricing stack can be exercised manually through a browser. The UI should let a user submit structured inputs or natural-language requests to the existing pricing agent orchestration layer and inspect the resulting recommendation, routing path, reliability, and missing-information guidance.

Follow-up hardening requirement:

- For the structured frontend path only, keep the user-entered contract term fixed in the final recommendation package so the displayed term stays consistent with the price basis.
- Do not change natural-language behavior in this fix.
- When the frontend request explicitly asks for live optimization or creative multi-hop pricing, the UI backend should use the existing live provider-backed services when config is available, rather than always using fake providers.
- Add a fallback-safe streaming UX for long-running live Module 8 multi-hop runs so the app does not appear hung.
- Do not change pricing logic, routing thresholds, or deterministic validation.
- In streaming mode, do not enforce an application-level timeout that interrupts valid long-running live LLM calls.
- Replace the comparable-deal retrieval layer with a hybrid nearest-neighbor flow that uses product family and region as the first hard filters, then ranks the eligible pool with embeddings.
- Keep the downstream deterministic pricing engine unchanged once the comparable set is selected.
- Prefer Hugging Face `BAAI/bge-m3` for live embedding retrieval when configured, while keeping offline development and tests runnable without a live embedding API.

This work must follow the guidance reviewed in `../EngineeringBestPractices.md`:

- think before coding
- keep the solution simple
- make surgical changes
- verify behavior before claiming completion
- create `spec.md` and `todo.md` first for this non-trivial task

## Goals

- Provide a manual browser-based input mechanism for the pricing agent.
- Reuse the existing Module 9 pricing agent as the source of truth.
- Support structured and natural-language request modes.
- Show human-readable output that is useful for manual testing.
- Keep the local app simple to run.
- Keep the structured frontend recommendation package internally coherent when a user enters a specific term.
- Let the frontend actually exercise the live evaluator-optimizer or live multi-hop provider when those paths are explicitly requested and configured.
- Show incremental progress for long-running live multi-hop runs in the lite frontend.
- Preserve the existing synchronous run path as a safe fallback if streaming is unavailable or fails.
- Make comparable retrieval more adaptive by switching from the legacy rules-scored matcher to an embedding-backed hybrid retriever.

## Non-Goals

- Do not redesign pricing logic.
- Do not introduce a production deployment architecture.
- Do not build a full design system or polished product UI.
- Do not add a broad API surface beyond what the lite UI needs.
- Do not require a frontend build toolchain for the minimum manual-test path.
- Do not change natural-language term-handling behavior in this pass.
- Do not redesign Module 7.5 or Module 8 provider abstractions.
- Do not fully redesign the live provider stack in this pass; deliver the smallest viable Module 8 streaming slice first.
- Do not make streaming mandatory for direct deterministic paths.
- Do not rewrite the downstream floor/target/ceiling, posture, guardrail, or escalation math as part of the retrieval migration.

## Assumptions And Constraints

- The frontend can be lightweight and local-only.
- The existing environment already has `fastapi` available.
- Missing critical commercial facts must remain missing, not inferred.
- The UI should stay aligned with the local-app pattern seen in `OptimizedResume`, but simplicity takes precedence over mirroring its exact React/Vite stack.
- The safest minimal path is a small FastAPI app that serves static HTML/CSS/JS and forwards requests into Module 9.
- The safest minimal streaming path is a POST endpoint that returns `text/event-stream` via FastAPI `StreamingResponse`, with frontend consumption via `fetch()` stream reading.
- Long live runs may exceed 450 seconds, so the streaming LLM call must not use a fixed application timeout that aborts an otherwise healthy stream.

## Implementation Approach

1. Add a tiny FastAPI app dedicated to the lite pricing UI.
2. Expose only the minimum endpoints:
   - `GET /health`
   - `POST /api/pricing-agent/run`
   - `GET /api/pricing-agent/examples`
   - `GET /` for the browser UI
3. Serve a static single-page frontend with:
   - structured input form
   - natural-language textarea
   - example loaders
   - result panels for routing, pricing, term package, reliability, and missing-information guidance
4. Reuse `PricingAgentService` directly in the backend.
5. Add focused API tests for the new local surface.
6. Add a live Module 8 streaming path that emits structured progress events and a final validated result over SSE-style streamed responses.
7. Keep the existing `/api/pricing-agent/run` endpoint unchanged as the fallback-safe synchronous path.

## Affected Files And Systems

- `pyproject.toml`
- `.gitignore` if static/frontend artifacts need ignoring
- `README.md`
- `spec.md`
- `todo.md`
- `scripts/` for local run helper(s)
- new app package or module for the lite UI server
- static frontend assets
- API tests
- `src/pricing_foundation/multi_hop_recommendation/`
- `src/pricing_foundation/evaluator_optimizer/config.py`
- `src/pricing_foundation/pricing_engine/`
- `tests/test_pricing_engine.py`
- `tests/test_commercial_recommendation.py`
- `tests/test_commercial_recommendation_hardening.py`

## Risks And Edge Cases

- Natural-language input may be incomplete; the UI must render structured missing-information results cleanly.
- Moderate-reliability cases may only suggest multi-hop; the UI should display that suggestion rather than pretending it ran.
- Live optimization and multi-hop live paths should remain optional and bounded.
- Static asset paths must work locally when served from FastAPI.
- Structured input can otherwise show a 24-month price with a 12-month recommended term if the entered term is not also treated as a fixed constraint in the UI path.
- The frontend must not misleadingly present a fake-provider run as if it were a live LLM run when the user explicitly requested live optimization or creative multi-hop.
- A live streaming response may stall silently if no progress events are emitted early, so the backend must send immediate stage events before the live provider call.
- Streaming transport failures must degrade cleanly to explicit fallback rather than leaving the browser hanging.
- Mid-stream provider read failures and abrupt stream termination must still end in an explicit fallback or terminal error event rather than a silent disconnect.
- Raw reasoning text should not be shown by default; progress updates should be sanitized and user-friendly.
- Embedding-backed retrieval may shift comparable cohorts materially, so some snapshots and guardrail-oriented tests may need to be refreshed to reflect the new matching contract.
- Live `bge-m3` retrieval requires HF inference credentials if we want the real hosted model instead of the offline local hash-embedding fallback.

## Verification Plan

1. Requirement: the local app serves a browser UI.
   - Verify with a FastAPI `TestClient` request to `/`.
   - Success proof: response status is `200` and contains the app shell markup.

2. Requirement: structured requests can run through the pricing agent.
   - Verify with an API test posting a structured payload to `/api/pricing-agent/run`.
   - Success proof: response includes routing decision, final mode, and final recommendation fields.

3. Requirement: natural-language requests can run conservatively.
   - Verify with an API test posting an NL payload.
   - Success proof: response includes normalized request data and either a recommendation or structured missing-information guidance.

4. Requirement: missing critical input is not hallucinated.
   - Verify with an API test using insufficient NL input.
   - Success proof: response route is `insufficient_input` and includes missing required fields.

5. Requirement: examples are available for manual testing.
   - Verify with an API test for `/api/pricing-agent/examples`.
   - Success proof: response returns both structured and natural-language examples.

6. Requirement: the UI assets remain valid for local use.
   - Verify by exercising the served HTML and JavaScript references through the backend tests.
   - Success proof: `/` responds successfully and the API endpoints used by the page respond with the expected contract.

7. Requirement: structured frontend requests keep the entered term fixed in the final recommendation package.
   - Verify with an API test posting a structured payload with `contract_length_months=24`.
   - Success proof: the final recommendation term package also returns `24` months.

8. Requirement: explicit live optimization requests use the live evaluator provider when config is available.
   - Verify with a focused test that patches the route-level service factory and asserts the live evaluator path is selected.
   - Success proof: the run uses an evaluator-optimizer service backed by the live provider constructor.

9. Requirement: explicit creative pricing requests use the live multi-hop provider when config is available.
   - Verify with a focused test that patches the route-level service factory and asserts the live multi-hop provider is selected.
   - Success proof: the run uses a multi-hop service backed by the live provider constructor.

10. Requirement: long-running live Module 8 calls stream progress without application-enforced interruption.
   - Verify with focused provider/service tests that the streaming path does not apply a fixed timeout and emits early progress events before waiting on the live provider.
   - Success proof: the streaming code path can operate with no codified overall timeout and yields progress events before the final result.

11. Requirement: the lite frontend can consume streamed progress and final results for creative multi-hop runs.
   - Verify with focused UI/backend tests using a stubbed streaming source.
   - Success proof: streamed events include progress updates and a final validated result payload.

12. Requirement: the existing synchronous run path remains available as fallback.
   - Verify with regression tests for `/api/pricing-agent/run`.
   - Success proof: current synchronous tests continue to pass unchanged.

13. Requirement: a live streaming failure after the provider has started still preserves baseline and emits a terminal event.
   - Verify with a focused Module 8 streaming test that raises a provider error after one streamed chunk.
   - Success proof: the event sequence includes `fallback_triggered` and ends with `final_result`.

14. Requirement: the frontend does not silently stop if the SSE stream ends without a final result.
   - Verify with a focused UI/backend test using a stubbed route-level service that emits no terminal event.
   - Success proof: the stream consumer receives an explicit terminal error/failure event or route-level fallback payload instead of silently ending.

15. Requirement: comparable retrieval uses product family and region as the first hard filters, then ranks the eligible pool by embedding similarity.
   - Verify with focused pricing-engine tests.
   - Success proof: top comparables for a stable scenario stay anchored on the requested region and product family.

16. Requirement: offline test and local development flows remain runnable without live HF inference.
   - Verify with a focused retriever-construction test.
   - Success proof: the default retriever falls back to the deterministic local hash embedding provider when no HF token is configured.
