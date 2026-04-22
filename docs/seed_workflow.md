# Synthetic Seed Workflow

This module uses a gated seed workflow so demos and normal setup always load a fixed canonical dataset from `data/seed/`.

## Normal Demo Flow

1. Initialize schema if needed.
2. Load the approved canonical CSV files from `data/seed/`.
3. Do not regenerate data during demos.

Use:

```powershell
py -3 scripts/load_canonical_seed.py
```

## Development Flow

1. Generate a deterministic candidate dataset into `data/candidate/`.
2. Evaluate the candidate with the independent realism harness.
3. Export to `data/seed/` only if the evaluator passes it.

### Generate Candidate

```powershell
py -3 scripts/generate_candidate_seed.py
```

### Load Candidate Into DuckDB

```powershell
py -3 scripts/load_candidate_seed.py
```

### Evaluate Candidate

```powershell
py -3 scripts/evaluate_candidate_seed.py
```

### Generate, Evaluate, and Approve Canonical Seed

```powershell
py -3 scripts/approve_candidate_seed.py
```

## Artifacts

- `data/candidate/`: deterministic candidate CSV files plus manifest
- `data/reports/candidate_evaluation.md`: human-readable realism report
- `data/reports/candidate_evaluation.json`: machine-readable realism report
- `data/seed/`: approved canonical dataset used by the normal setup flow

## Acceptance Gate

Canonical export happens only if:

- all structural checks pass
- all critical realism checks pass
- non-critical checks meet the configured pass-rate threshold
- required analysis-oriented validation queries return meaningful results

## Default Thresholds

- expected accounts: exact match to configured account count
- opportunity count: between `1.7x` and `3.0x` account count
- target win rate: `0.40 +/- 0.03`
- non-critical pass-rate threshold: `0.85`
- won contract coverage: at least `0.90`
- lost deals with no pricing history: at least `0.10`
- price-loss share: between `0.15` and `0.45`
