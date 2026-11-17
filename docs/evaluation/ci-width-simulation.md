# Expected confidence-interval width: simulation (before freezing)

This replaces the rough guess in pre-registration §9 ("roughly ±0.05 to ±0.12") with a simulation over the real held-out structure. **It is a planning estimate, not a result.** No model was called, and no held-out content was read beyond counts.

## Method (`eval/simulate.py`)

- **Structure (counts only):** 30 held-out bundles with 93 ground-truth keys (at most 8 per bundle) and 1,568 candidate checks that are not keys.
  - A candidate check is one per document pair and shared reconciliation field (ADR 0011 field map), plus the within-document rules that apply to each document type.
- **Simulated arms:** each ground-truth key is missed with probability `miss`. Each candidate check that is not a key becomes a false positive with probability `fp`. Each assumption gets 200 simulated datasets (seed 4242).
- **Intervals:** each simulated dataset goes through the same paired bundle bootstrap as the frozen analysis (95% percentile interval), with 2,000 resamples per dataset; the frozen analysis uses 10,000. Half-widths are averaged over the 200 datasets.
- **Differences:** for A − B, the two arms' errors are simulated independently. Real errors are likely positively correlated, because both arms read the same documents, which would narrow the interval. The difference widths below are therefore conservative.

## Single-arm pooled F1: expected 95% CI half-width

| Miss rate | FP rate per check | Mean F1 | Mean half-width | 90th percentile half-width |
|---|---|---|---|---|
| 0.05 | 0.002 | 0.959 | ±0.028 | ±0.038 |
| 0.05 | 0.01 | 0.897 | ±0.049 | ±0.061 |
| 0.05 | 0.02 | 0.833 | ±0.065 | ±0.077 |
| 0.10 | 0.002 | 0.932 | ±0.038 | ±0.048 |
| 0.10 | 0.01 | 0.872 | ±0.055 | ±0.066 |
| 0.10 | 0.02 | 0.804 | ±0.069 | ±0.081 |
| 0.20 | 0.002 | 0.874 | ±0.052 | ±0.067 |
| 0.20 | 0.01 | 0.815 | ±0.063 | ±0.074 |
| 0.20 | 0.02 | 0.750 | ±0.074 | ±0.087 |
| 0.30 | 0.002 | 0.807 | ±0.065 | ±0.080 |
| 0.30 | 0.01 | 0.749 | ±0.076 | ±0.093 |
| 0.30 | 0.02 | 0.688 | ±0.083 | ±0.097 |

## Paired difference F1(A) − F1(B): expected 95% CI half-width

| A (miss, FP) | B (miss, FP) | Mean difference | Mean half-width | Share of simulations with the CI entirely above 0 |
|---|---|---|---|---|
| 0.10, 0.002 | 0.20, 0.01 | +0.118 | ±0.074 | 0.935 |
| 0.10, 0.002 | 0.30, 0.02 | +0.239 | ±0.088 | 1.000 |
| 0.05, 0.002 | 0.10, 0.002 | +0.026 | ±0.047 | 0.225 |
| 0.20, 0.01 | 0.20, 0.01 | −0.003 | ±0.083 | 0.040 |

## Reading

- **Single arm:** expect a 95% half-width of about **±0.03 to ±0.08**, wider for weaker arms.
- **A − B difference:** expect about **±0.05 to ±0.09**.
- **What can be detected:** with 30 held-out bundles, the decision rule detects a true F1 gap of about 0.12 most of the time (94% in this simulation). A gap of about 0.03 is usually *not* demonstrated (22%).
- **Equal arms:** when the arms are equal, the interval excludes 0 in about 4% of simulations. That is consistent with a 95% two-sided interval, given 200 simulations.

Reproduce: `PYTHONPATH=backend/src:. backend/.venv/bin/python -m eval.simulate --split heldout --heldout-manifest-sha256 <manifest overall_sha256>` (held-out is locked otherwise; the simulation reads counts only), about 50 s on the development machine.
