# Pricing Foundation

Pricing Foundation is a local-first B2B pricing decision support repository built on a governed DuckDB dataset. It combines a normalized historical deal model, governed semantic views, a comparable-deal retrieval layer, a deterministic pricing engine, a commercial recommendation layer, optional live LLM refinement paths, and a lightweight FastAPI frontend for manual testing.

The project is designed to be useful in two modes:

- offline and deterministic for development, testing, and review
- optionally live for Hugging Face embedding retrieval and OpenRouter-backed refinement / multi-hop exploration

## What This Repository Does

At a high level, the repository answers:

- what similar historical deals look like
- what price floor / target / ceiling is supported by those analogs
- how reliable that recommendation is
- which commercial levers or constraints matter before an offer is sent

It does this without letting the LLM invent pricing logic. The core recommendation path is deterministic and data-backed. Live model usage is layered on top of that deterministic base, not used as a substitute for it.

## Architecture

The repository is organized into a stack:

1. `data/`
   Approved canonical seed data and the DuckDB database.
2. `src/pricing_foundation/schema.py` and `seed/`
   Normalized base schema plus candidate/canonical seed workflows.
3. `src/pricing_foundation/semantic.py`
   Governed semantic views used by downstream analytics and pricing logic.
4. `src/pricing_foundation/pricing_engine/`
   Comparable retrieval, price bands, win-rate sensitivity, contract term benchmarks, and reliability scoring.
5. `src/pricing_foundation/commercial_recommendation/`
   Converts Module 4 benchmark facts into a decision-ready commercial package.
6. `src/pricing_foundation/evaluator_optimizer/`
   Optional evaluator/refinement flow, testable offline and optionally live via OpenRouter.
7. `src/pricing_foundation/multi_hop_recommendation/`
   Optional bounded exploratory path for sparse or creative pricing situations.
8. `src/pricing_foundation/pricing_agent/`
   Orchestrates structured or natural-language requests across the stack.
9. `src/pricing_foundation/ui_app/`
   Small FastAPI + static frontend for local manual testing.

## How The Pricing Engine Works

The pricing engine is deterministic and retrieval-grounded.

### 1. Historical benchmark pool

Historical pricing facts are loaded from governed semantic views in DuckDB. The benchmark pool is restricted to valid historical records with the required pricing fields present.

### 2. Hard pre-filter

Before embeddings are used, the comparable search is narrowed by:

- `region`
- `product_family`

If the exact pool is too thin, the retriever broadens gracefully instead of failing immediately.

### 3. Comparable retrieval

The current retriever is hybrid:

- embeddings provide semantic neighborhood ranking
- structured scoring still rewards exact business matches such as lifecycle, segment, bundle, support tier, implementation complexity, term, and scale drivers

By default the live embedding path uses Hugging Face feature extraction with `BAAI/bge-m3`. If Hugging Face is unavailable or disabled, the system can fall back to a deterministic local hash embedding provider.

### 4. Returned comparable set

The engine returns the top requested comparable deals, typically `15`, ordered by strongest overall comparable match.

### 5. Price-band construction

Price floor / target / ceiling are not built from the entire thresholded retrieval pool anymore. To keep the band tighter and more commercially useful, the current implementation caps band construction to the top `50` scored comparables.

Signals used include:

- annualized contract value
- price per user
- price per 1000 transactions
- implementation fee

### 6. Reliability and commercial packaging

The engine also produces:

- historical win-rate sensitivity
- contract term benchmarks
- recommendation reliability
- decision-ready commercial guidance in the commercial recommendation layer

## Data Needed In A Real Setting

The seeded DuckDB data in this repository is demo data. Its main purpose is to illustrate the shape, quality, and coverage of the historical pricing data the engine needs in production.

In a real deployment, this engine needs historical deal-level data with enough consistency to answer three questions:

- what similar deals looked like
- what commercial outcomes those deals produced
- what pricing and contract structure was actually agreed

### Minimum historical data required

At a minimum, the engine needs one historical record per opportunity or contract with:

- customer segment
- sales region
- lifecycle type such as `net_new`, `renewal`, or `expansion`
- product family
- bundle shape or single-product flag
- contract length
- support tier
- implementation complexity
- annualized contract value
- total contract value
- implementation fee
- outcome such as won/lost

Without those fields, the engine cannot build credible benchmark-ready comparables.

### Strongly recommended enrichment

The engine becomes materially better when historical records also include:

- user count
- annual transaction volume
- effective discount percent
- competitor present flag
- competitor name
- contract terms such as overage policy, payment terms, renewal uplift, and volume commitments
- pricing detail completeness or data quality flags

These fields improve both comparable retrieval and the downstream commercial explanation layer.

### Where this data usually comes from

In a real company, the required data typically comes from a blend of:

- CRM opportunity data
- quoting / CPQ systems
- contract management systems
- billing / finance systems
- implementation or professional services systems
- product usage / telemetry systems
- win-loss or competitive intelligence records

This project assumes those sources have been normalized into a governed analytical model before the pricing engine uses them.

### What “good” production data looks like

For this engine to be trustworthy, historical pricing data should be:

- standardized across regions and business units
- linked by stable account, opportunity, contract, and product identifiers
- complete enough to distinguish benchmark-ready records from partial records
- auditable so that final price metrics can be traced back to source systems
- governed so that semantic views expose only approved fields and calculations

### Benchmark-ready vs thin data

Not every historical deal should be treated equally.

The engine works best when production data can distinguish:

- benchmark-ready records
  complete pricing facts, reliable commercial metadata, clear deal outcome
- mature-pricing records
  useful for win-rate sensitivity and broader commercial analysis
- partial records
  allowed in the warehouse, but not trusted for pricing benchmarks

This is why the repository includes flags such as benchmark readiness, maturity, and completeness. In production, those flags should come from explicit governance rules rather than ad hoc judgment at query time.

### Practical guidance for adoption

If someone wants to use this engine on real data, the first implementation task is usually not model tuning. It is building a clean historical pricing dataset with:

- consistent opportunity-to-contract linkage
- normalized product family mapping
- reliable region and segment values
- repeatable calculation of annualized and total contract value
- explicit handling of missing implementation fees, discounts, and usage drivers

The quality of the recommendation is limited by the quality of that historical foundation.

### How to interpret the seeded data in this repo

Treat the seed as:

- an example of the domains and fields the engine expects
- a way to exercise the retrieval and recommendation stack locally
- a reference for what benchmark-ready historical records might look like

Do not treat it as a substitute for a real production historical pricing warehouse.

## Key Design Principles

- deterministic first: baseline pricing logic is data-backed and reproducible
- governed data only: downstream pricing logic works from approved semantic views
- bounded live AI: live providers refine or synthesize on top of deterministic evidence
- local-first development: the repository should be usable without external services
- testability: core behavior is covered by offline tests

## Repository Layout

```text
PricingProject/
|-- README.md
|-- pyproject.toml
|-- .env.example
|-- data/
|   |-- seed/
|   `-- pricing_foundation.duckdb
|-- docs/
|   |-- commercial_recommendation.md
|   |-- evaluator_optimizer.md
|   |-- evaluator_optimizer_live.md
|   |-- multi_hop_recommendation.md
|   |-- pricing_agent.md
|   |-- pricing_engine.md
|   |-- schema.md
|   |-- seed_workflow.md
|   `-- semantic_contract.md
|-- scripts/
|   |-- init_duckdb_schema.py
|   |-- load_canonical_seed.py
|   |-- run_pricing_scenarios.py
|   |-- run_commercial_recommendations.py
|   |-- run_pricing_agent.py
|   |-- run_pricing_frontend.py
|   |-- run_evaluator_optimizer_demo.py
|   |-- run_evaluator_optimizer_live.py
|   `-- run_multi_hop_recommendation_live.py
|-- src/
|   `-- pricing_foundation/
|       |-- commercial_recommendation/
|       |-- evaluator_optimizer/
|       |-- multi_hop_recommendation/
|       |-- pricing_agent/
|       |-- pricing_engine/
|       |-- seed/
|       |-- ui_app/
|       |-- schema.py
|       `-- semantic.py
`-- tests/
```

## Installation

Python `3.11+` is required. The repo has been exercised locally with Python `3.14`.

Install the package and dev dependencies:

```powershell
py -3 -m pip install -e .[dev]
```

## Initial Setup

Initialize the DuckDB schema:

```powershell
py -3 scripts/init_duckdb_schema.py
```

Load the approved canonical seed and apply governed semantic views:

```powershell
py -3 scripts/load_canonical_seed.py
```

This is the normal setup flow. It loads the fixed approved seed from `data/seed/` and applies the semantic layer. It does not regenerate synthetic data.

## Environment Configuration

Copy `.env.example` to `.env` and fill in only the providers you intend to use.

Typical optional settings:

```env
HF_TOKEN=...
COMPARABLE_RETRIEVAL_PROVIDER=huggingface
HUGGINGFACE_EMBEDDING_MODEL=BAAI/bge-m3

OPENROUTER_API_KEY=...
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_MODEL=...
```

Notes:

- if Hugging Face is not configured, the retriever can use local hash embeddings
- transient Hugging Face transport failures now fall back to local hash embeddings instead of crashing the request
- OpenRouter is optional and only needed for the live evaluator / multi-hop paths

## Running The Project

### Pricing engine scenarios

```powershell
py -3 scripts/run_pricing_scenarios.py
```

### Commercial recommendation scenarios

```powershell
py -3 scripts/run_commercial_recommendations.py
```

### Pricing agent CLI

```powershell
py -3 scripts/run_pricing_agent.py
```

### Local frontend

```powershell
py -3 scripts/run_pricing_frontend.py
```

Then open:

```text
http://127.0.0.1:8000
```

The frontend supports:

- structured pricing requests
- natural-language pricing requests
- top comparable display
- raw JSON inspection
- streamed live progress for the multi-hop path when configured

## Testing

Run the full test suite:

```powershell
py -3 -m pytest -p no:cacheprovider
```

The tests are designed so the core stack remains verifiable offline. Live providers are not required for standard test execution.

## Live vs Offline Behavior

### Offline-safe path

Works without secrets:

- DuckDB schema + seed
- semantic views
- pricing engine
- commercial recommendation layer
- pricing agent baseline routing
- evaluator-optimizer tests using stubbed providers

### Live optional path

Requires provider configuration:

- Hugging Face embeddings for live comparable retrieval
- OpenRouter for evaluator optimization or multi-hop synthesis

The live path is bounded by deterministic validation and fallback behavior.

## Seed Workflow

Normal users should load the approved canonical seed only.

Development-only seed commands:

```powershell
py -3 scripts/generate_candidate_seed.py
py -3 scripts/evaluate_candidate_seed.py
py -3 scripts/approve_candidate_seed.py
```

More detail lives in [docs/seed_workflow.md](docs/seed_workflow.md).

## Useful Documentation

- [docs/schema.md](docs/schema.md)
- [docs/semantic_contract.md](docs/semantic_contract.md)
- [docs/pricing_engine.md](docs/pricing_engine.md)
- [docs/commercial_recommendation.md](docs/commercial_recommendation.md)
- [docs/evaluator_optimizer.md](docs/evaluator_optimizer.md)
- [docs/evaluator_optimizer_live.md](docs/evaluator_optimizer_live.md)
- [docs/multi_hop_recommendation.md](docs/multi_hop_recommendation.md)
- [docs/pricing_agent.md](docs/pricing_agent.md)

## Operational Notes

- `data/*.duckdb` artifacts are ignored by git
- `.env` is ignored by git
- temp caches such as `__pycache__/`, `.tmp/`, and `pytest-cache-files-*` should not be committed
- if live Hugging Face retrieval is slow or flaky, the app can still complete via local fallback
- if you want reproducible local results during development, prefer the offline/local retrieval path

## Current Status

This repository is already beyond a pure data-foundation prototype. It now contains:

- governed analytics foundations
- a working deterministic pricing engine
- a working commercial recommendation layer
- optional live retrieval and live synthesis paths
- a local UI for manual testing

That makes it suitable both for continued product exploration and for engineering hardening before broader deployment.
