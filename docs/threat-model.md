# CargoMind — Threat Model (outline)

Status: Draft outline (Phase 1). It will be expanded with test references as controls are implemented. AC-nn refers to acceptance criteria in `docs/spec.md`.

## 1. System context

Single-user local app: browser → FastAPI on `127.0.0.1` → SQLite and local file storage. The backend calls the Google Gemini API (free tier) over HTTPS; Tesseract OCR runs locally as a separate process. A static recorded demo may be published to GitHub Pages in Phase 7 (after approval). There is no authentication in v1 (ADR 0023).

## 2. Assets

| ID | Asset | Why it matters |
|---|---|---|
| AS1 | `GEMINI_API_KEY` (and the dormant `MISTRAL_API_KEY`) | Account abuse, quota exhaustion |
| AS2 | Uploaded documents and extracted text | May contain commercial data; must not leak to logs or the repo |
| AS3 | Extracted fields, validation and reconciliation results | Integrity of the core output |
| AS4 | Human-confirmed values and review decisions | Final authority; must not be overwritten |
| AS5 | Audit trail | Accountability; must be append-only |
| AS6 | Evaluation dataset, manifest, cache and pre-registration | Credibility of any reported result |
| AS7 | Developer machine (8 GB Mac) | Parsing untrusted files locally |
| AS8 | Source repository and CI | Supply chain; published code |
| AS9 | Monthly token budget / free-tier quota | Availability of the model |

## 3. Trust boundaries

| ID | Boundary |
|---|---|
| TB1 | User / browser ↔ API (uploads, review actions) |
| TB2 | Uploaded file bytes ↔ parsers (pypdf, Pillow, OCR) |
| TB3 | Document text ↔ model prompt (untrusted text into the LLM) |
| TB4 | Model output ↔ pipeline (untrusted output into the DB) |
| TB5 | Backend ↔ Gemini API (network, third-party data use; free-tier inputs may be used to improve Google's products and read by human reviewers) |
| TB6 | Repo ↔ public GitHub / CI / Pages (publication, dependencies) |
| TB7 | Process ↔ logs, exports and recorded demo files (data egress) |

## 4. STRIDE per boundary

| Boundary | S | T | R | I | D | E |
|---|---|---|---|---|---|---|
| TB1 | Reviewer name is unauthenticated (accepted limitation, ADR 0023) | Forged review requests from other local pages (CSRF); mitigated by a localhost bind, an explicit CORS allowlist from config with no wildcard (AC-65) and a JSON-only content type | A reviewer denies an action; audit records the entered name only | API exposed on a LAN interface; mitigated by binding to `127.0.0.1`. Error responses leaking internals; mitigated by the single error shape without stack traces (AC-67) | Request and upload floods; mitigated by API rate limiting (AC-66), size limits and the single worker | — |
| TB2 | Spoofed file type (AC-01, AC-02) | Path traversal in the filename (AC-07) | — | Embedded files or scripts extracted; mitigated because they are never extracted or executed (ADR 0016) | Decompression bombs, huge images, page floods (AC-03 to AC-06) | Parser bugs leading to code execution; mitigated by the pure-Python parser in a killable subprocess with a timeout and memory cap (ADR 0016, AC-06), limits and pinned versions |
| TB3 | Fake system or assistant turns in the text (AC-51) | Injected instructions to alter values (AC-52) | — | Text instructing the model to repeat other content; the model only sees one page | Text inducing long outputs; capped by the max-token limit | The model gaining actions is prevented: no tools exist (AC-53) |
| TB4 | Output posing as a human confirmation is prevented: review status is set only by the API (AC-40) | Invalid or fabricated values (AC-21, AC-24) | Unattributed AI values; mitigated by provider, model, version and prompt version recorded on each field (AC-19) | — | Malformed-output retry loops; mitigated by bounded retries (AC-21) | Output changing statuses or approvals is prevented (AC-38, AC-53) |
| TB5 | API endpoint spoofing; mitigated by the HTTPS default and a configured base URL | — | Calls not attributable; mitigated by model-call records | Data sent to a provider that may train on inputs (see §7) | Rate limits and quota (AC-14 to AC-17) | — |
| TB6 | Malicious dependency or action (§8) | Tampered CI actions; mitigated by SHA pinning | — | Secrets in git history (§6) | — | Over-privileged CI token; mitigated by least privilege |
| TB7 | — | Formula injection in CSV (AC-46) | — | Document text or secrets in logs or audit (AC-44, AC-61); real data in the recorded demo (AC-50) | Log growth | — |

## 5. Uploads

Controls: magic-byte detection, streaming size limit, page, pixel and decompression limits, parse timeout, rejection of encrypted PDFs, UUID storage outside served directories with mode 0600, SHA-256 stored, `nosniff` on file responses, and per-document failure isolation (ADR 0016; AC-01 to AC-08, AC-13).

## 6. Secrets

- The key lives only in `.env` (gitignored; `.env.example` holds names only).
- Never printed, logged or returned. A log redaction filter, plus a canary test that the key value never appears in logs, errors, audit or exports (AC-44, AC-61).
- `gitleaks dir .` runs before commits. `gitleaks git .` scans full history before anything is published. gitleaks also runs in CI.
- CI never needs the key: integration tests do not run in CI.

## 7. Data leakage and free-tier training

- The free tier may use inputs for training. Only synthetic or public documents are ever sent to the model API (CLAUDE.md rule 6). `generateContent` is stateless; the Interactions API, which stores requests server-side by default, is not used (ADR 0026).
- **Controls:**
  - The live-mode upload screen shows a notice that documents are sent to a third-party API and must be synthetic or public.
  - The README states the same.
  - The evaluation uses only generated documents.
- **Residual risk:** the app cannot technically detect real documents. This is a user-responsibility control and is documented.
- Logs and audit events contain IDs and metadata only, never document text.
- The recorded demo contains only outputs from synthetic evaluation documents (AC-50).

## 8. Supply chain

- Pinned dependencies via the `uv.lock` and `package-lock.json` lockfiles.
- Every install needs explicit approval, and licences are checked (no AGPL).
- GitHub Actions are pinned by full SHA, with `permissions: contents: read` by default.
- Docker images are built only in CI, never run locally.
- The font (Inter, OFL) and icons (Lucide, ISC) are vendored or installed from npm; no CDN at runtime.

## 9. Integrity of evaluation results

Manifest and hashes committed before the held-out run; pre-registration frozen and tagged; the cache is never hand-edited; deviation log (ADR 0021). This protects AS6 against unintentional tuning on held-out data.

## 10. Mitigations → acceptance criteria

| Threat area | Criteria |
|---|---|
| File type spoofing, traversal, bombs | AC-01 to AC-08 |
| Worker robustness, DoS | AC-06, AC-12, AC-13, AC-14 to AC-17, AC-66 |
| Cross-origin requests, error leakage | AC-65, AC-67 |
| Fabricated or invalid AI output | AC-18 to AC-22, AC-24 to AC-26 |
| Prompt injection | AC-51 to AC-53 |
| Overwriting human decisions | AC-38, AC-40, AC-41 |
| Repudiation, audit integrity | AC-42, AC-43 |
| Secret and content leakage | AC-44, AC-61 |
| Export injection | AC-46 |
| Recorded demo leakage | AC-48 to AC-50 |
| Layering (model access isolation) | AC-31, AC-53 |

## 11. Open items

- Parse isolation is decided: a killable subprocess (ADR 0016). Verify the memory-cap mechanism on macOS in Phase 2, since `setrlimit` address-space limits are unreliable there.
- CSRF specifics in Phase 2: the CORS allowlist is decided (AC-65); a required custom header is still open.
- OCR provider threat details once ADR 0007 is accepted.
