# Expected confidence-interval width: simulation (before freezing)

**A planning estimate, not a result.** No model was called. No held-out content was read beyond counts: per bundle, the number of ground-truth keys and the number of candidate checks.

**Current version: truth-v2, re-run 2026-11-19 (Phase 4c)** on the held-out structure after the truth-v2 change (pre-registration §3, §13). Output: `docs/evaluation/ci-width-simulation-truth-v2.json`. The first run (2026-11-17, truth-v1: 93 keys, 1,568 checks) is in git history; its half-widths were 0.002–0.005 narrower than these (fewer keys now).

## Method (`eval/simulate.py`)

- **Structure (counts only):** 30 held-out bundles with 86 ground-truth keys (at most 8 per bundle) and 1,575 candidate checks.
  - There is one candidate check per document pair and shared reconciliation field (ADR 0011 field map), plus one per within-document rule that applies to each document type.
- **Simulated arms:** each ground-truth key is missed with probability `miss`. Each candidate check that is not a key becomes a false positive with probability `fp`. Each assumption gets 200 simulated datasets (seed 4242).
- **Intervals:** each simulated dataset goes through the same paired bundle bootstrap as the frozen analysis (95% percentile interval). The simulation uses 2,000 resamples per dataset; the frozen analysis uses 10,000. Half-widths are averaged over the datasets.
- **Differences are conservative.** For A − B, the two arms' errors are simulated independently. Real errors are likely positively correlated, because both arms read the same documents, and that would narrow the interval.

## Single-arm pooled F1: expected 95% CI half-width

| Miss rate | FP rate per check | Mean F1 | Mean half-width | 90th percentile half-width |
|---|---|---|---|---|
| 0.05 | 0.002 | 0.958 | ±0.030 | ±0.040 |
| 0.05 | 0.01 | 0.891 | ±0.053 | ±0.065 |
| 0.05 | 0.02 | 0.822 | ±0.070 | ±0.082 |
| 0.10 | 0.002 | 0.930 | ±0.040 | ±0.050 |
| 0.10 | 0.01 | 0.866 | ±0.059 | ±0.070 |
| 0.10 | 0.02 | 0.793 | ±0.073 | ±0.085 |
| 0.20 | 0.002 | 0.872 | ±0.054 | ±0.070 |
| 0.20 | 0.01 | 0.809 | ±0.067 | ±0.079 |
| 0.20 | 0.02 | 0.740 | ±0.079 | ±0.091 |
| 0.30 | 0.002 | 0.805 | ±0.068 | ±0.086 |
| 0.30 | 0.01 | 0.742 | ±0.079 | ±0.094 |
| 0.30 | 0.02 | 0.679 | ±0.088 | ±0.102 |

## Paired difference F1(A) − F1(B): expected 95% CI half-width

| A (miss, FP) | B (miss, FP) | Mean difference | Mean half-width | Share of simulations with the CI entirely above 0 |
|---|---|---|---|---|
| 0.10, 0.002 | 0.20, 0.01 | +0.123 | ±0.077 | 0.930 |
| 0.10, 0.002 | 0.30, 0.02 | +0.247 | ±0.092 | 1.000 |
| 0.05, 0.002 | 0.10, 0.002 | +0.026 | ±0.050 | 0.220 |
| 0.20, 0.01 | 0.20, 0.01 | -0.003 | ±0.087 | 0.035 |

## Reading

- **Single arm:** expect a 95% half-width of about **±0.03 to ±0.09**, wider for weaker arms.
- **A − B difference:** expect about **±0.05 to ±0.09**.
- **What can be detected:** with 30 held-out bundles, the decision rule detects a true F1 gap of about 0.12 most of the time (93% in this simulation). A gap of about 0.03 is usually *not* demonstrated (22%).
- **Equal arms:** when the arms are equal, the interval lies entirely above 0 in 3.5% of simulations (expected about 2.5% for a 95% two-sided interval; 7 of 200).
- **Dev context, not a prediction:** on dev pass 3, A and B differed by +0.009 F1. A held-out gap of that size would almost certainly not be demonstrated.

Reproduce: `PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.simulate --split heldout --heldout-manifest-sha256 <manifest overall_sha256>`. Held-out is locked otherwise, and the simulation reads counts only.
