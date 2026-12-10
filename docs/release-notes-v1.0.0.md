# CargoMind v1.0.0 — release notes (draft)

CargoMind checks shipment documents (commercial invoices, packing lists, bills of lading, purchase orders) against each other. An LLM extracts the fields; deterministic code validates them, reconciles them across documents and links every finding to the page and excerpt behind it; a person resolves the exceptions, with a full audit trail.

## Highlights

- **Evidence-first review.** Every value shows where it came from and whether its excerpt was found on the cited page. Values are labelled AI-extracted, validated, uncertain or human-confirmed, and the model never overwrites a human-confirmed value.
- **Bounded model use.** The Gemini API (free tier) is called only for page-scoped extraction, and for classification when keyword rules are inconclusive. Call budgets are fixed and retries bounded, and the job pauses instead of inventing output.
- **A pre-registered evaluation, run once:** see "Evaluation" below.
- **A recorded demo:** https://asad-104.github.io/cargomind/. It is static and read-only and needs no key. It shows recorded outputs on synthetic documents and is labelled "Recorded demo" on every screen.

## Evaluation

The held-out run of 2026-11-30, on 30 synthetic shipments with 86 planted discrepancies:

| Arm | Discrepancy-detection F1 (95% CI) |
|---|---|
| Full workflow | 0.867 (0.742 – 0.969) |
| Label-anchored regex baseline | 0.018 (0.000 – 0.043) |
| LLM as the checker instead of code rules | 0.439 (0.327 – 0.566) |

- **What the result measures:** robustness to document layouts the baseline was not written for. On the development layouts the baseline was level (0.894 vs 0.902). A layout-independent baseline was not tested.
- **Limits:** the data is synthetic and was made by the same author; one model and one run.

## Get started

See the README's Quick start. The demo needs only Node and `make`. The full app needs Python 3.12 with `uv`, Node, `make`, Tesseract, and optionally a free-tier Gemini key.

## Known limitations

Single user with no authentication; synthetic data only; free-tier quotas. The full list is in [limitations.md](limitations.md).

## Documents

- [Held-out report](evaluation/heldout-report.md)
- [Pre-registration](evaluation/preregistration.md)
- [Claims ledger](claims.md)
- [Pre-publication audit](pre-publish-audit.md)
- [Changelog](../CHANGELOG.md)
