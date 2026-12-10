# CargoMind — Threat model

Status: complete for v1 (Phase 6, 2026-12-09). Each threat below is mapped to its mitigation and the test that proves it; where no test exists, the gap is stated. Test paths are under `backend/tests/` unless they start with `frontend/`. AC-nn refers to `docs/spec.md`; the full AC → test list is `docs/ac-coverage.md`.

## 1. System context

- **The app:** a single-user local app. The browser talks to FastAPI on `127.0.0.1`, which uses SQLite and local file storage.
- **External calls:** the backend calls the Google Gemini API (free tier) over HTTPS. Tesseract OCR runs locally as a separate process.
- **The public part:** a static recorded demo (no backend, no key) is built for GitHub Pages. Publishing it, and the repository, needs explicit approval (CLAUDE.md rule 3).
- **No authentication** in v1 (ADR 0023).

```mermaid
flowchart LR
  user([Reviewer in a browser]) -- TB1 --> api[FastAPI on 127.0.0.1]
  api -- TB2 --> sandbox[[Parser subprocess<br/>pypdf, pypdfium2, Pillow]]
  api --> db[(SQLite + files<br/>data/)]
  api -- TB3/TB4 --> gw[Model gateway]
  gw -- TB5 HTTPS --> gemini[(Gemini API<br/>free tier)]
  api -- TB2 --> tess[[Tesseract process]]
  repo[(Git repo)] -- TB6 --> ci[GitHub Actions]
  repo -- TB8 --> pages[(Recorded demo<br/>GitHub Pages)]
  api -- TB7 --> out[Logs, audit, exports]
```

## 2. Assets

| ID | Asset | Why it matters |
|---|---|---|
| AS1 | `GEMINI_API_KEY` (and the dormant `MISTRAL_API_KEY`) | Account abuse, quota exhaustion |
| AS2 | Uploaded documents and their page text | May contain commercial data; must not leak to logs, the repo or the demo |
| AS3 | Extracted fields, validation and reconciliation results | Integrity of the core output |
| AS4 | Human-confirmed values and review decisions | Final authority; AI must never overwrite them |
| AS5 | Audit trail | Accountability; append-only |
| AS6 | Evaluation datasets, manifest, cache, pre-registration, results | Credibility of the reported result |
| AS7 | Developer machine (8 GB Mac) | Parses untrusted files locally |
| AS8 | Source repository, CI, dependencies | Supply chain and published code |
| AS9 | Monthly token budget and free-tier quota | Availability of the model |
| AS10 | The public recorded demo | Anything in it is public forever |

## 3. Trust boundaries

| ID | Boundary |
|---|---|
| TB1 | Browser ↔ API (uploads, review actions) |
| TB2 | Uploaded bytes ↔ parsers and renderers (pypdf, pypdfium2, Pillow, Tesseract) |
| TB3 | Document text ↔ model prompt (untrusted text into the LLM) |
| TB4 | Model output ↔ pipeline and database (untrusted output in) |
| TB5 | Backend ↔ Gemini API (network; the free tier may use inputs) |
| TB6 | Repository ↔ CI, dependencies and actions (supply chain) |
| TB7 | Process ↔ logs, audit, exports (data egress) |
| TB8 | Repository ↔ the public recorded demo (publication) |

## 4. STRIDE per boundary

Each cell: threat → mitigation → **test**.

### TB1 Browser ↔ API

| | Threat | Mitigation | Proved by |
|---|---|---|---|
| S | The reviewer name is unauthenticated | Accepted limitation (ADR 0023); the name is recorded on every action | `test_review_export.py` (reviewer required, AC-41) |
| T | Another local web page forges requests (CSRF) | Loopback bind; CORS allowlist from config, wildcard refused at start; JSON-only bodies | `test_security_defaults.py::test_api_binds_to_loopback_by_default`; `test_api_contract.py::test_cors_allowlist`; `test_unit_core.py::test_cors_wildcard_rejected_at_startup` |
| R | A reviewer denies an action | Append-only audit with actor and time | `test_db_and_queue.py::test_audit_events_are_append_only` |
| I | Error responses leak internals or input | One error shape, no stack traces, validation messages without input values | `test_api_contract.py::test_every_route_errors_use_the_single_shape`, `::test_validation_errors_do_not_echo_input` |
| D | Request or upload floods | Per-client rate limits (AC-66), streaming size cap, one worker | `test_api_contract.py::test_general_and_upload_rate_limits`; `test_api_uploads.py::test_stream_stops_reading_at_the_cap` |
| E | Status or approval set by a crafted body | `PATCH` rejects `status` and unknown fields; approval checks blockers | `test_api_contract.py` (AC-62); `test_review_export.py` (AC-41) |

### TB2 Uploaded bytes ↔ parsers

| | Threat | Mitigation | Proved by |
|---|---|---|---|
| S | Spoofed type (extension or MIME) | Magic-byte detection only (AC-01, AC-02) | `test_api_uploads.py::test_wrong_magic_bytes_rejected_415`, `::test_renamed_png_detected_by_bytes`; corpus cases `windows-exe`, `zip-archive`, `svg-image`, `pdf-leading-space` |
| T | Path traversal or hostile names | Stored by server UUID in the storage root; display name sanitised (AC-07) | `test_api_uploads.py::test_path_traversal_names_never_reach_storage`; corpus cases `name-0`…`name-6` |
| I | Embedded files or scripts extracted or run | Never extracted or executed; files served with `nosniff` | `test_upload_hostile_corpus.py::test_hostile_corpus_is_rejected_or_fails_safely` (`pdf-javascript-launch-embedded`); `test_api_uploads.py::test_document_metadata_and_file_download` |
| D | Decompression bombs, huge images, page floods, deep nesting, cycles | Decompression cap totalled across streams; header-only pixel check; page limit; parser in a killable subprocess with timeout and memory cap; structural limits reported as `unreadable_pdf` | `test_api_uploads.py::test_pdf_resource_limits_mark_document_failed`, `::test_image_pixel_limit_rejected_422`, `::test_pdf_page_limit_rejected_422`; `test_upload_hostile_corpus.py` (49 cases, below); `test_sandbox_and_probe.py` |
| E | Parser bug leads to code execution | Pure-Python pypdf and pypdfium2 in a separate process with limits; pinned versions; `pip-audit` | `test_sandbox_and_probe.py`; `make audit` (CI job `audit`) |

**Hostile upload corpus** (`tests/helpers/hostile.py`, generated from fixed seeds; `pytest -s tests/test_upload_hostile_corpus.py` prints the table). Result on 2026-12-09, 49 cases:
- **Truncated and corrupt PDFs (13):** 12 failed `unreadable_pdf`; 1 (a bad `startxref`) was repaired by pypdf and processed.
- **Wrong magic bytes (11):** 9 rejected `unsupported_media_type`, 1 empty file rejected `empty_file`, and 1 PNG named `.pdf` processed as a PNG.
- **Images (7):**
  - 2 declaring 100,000² and 65,000² pixels were rejected `too_many_pixels` before decoding;
  - 4 truncated, zero-size or bad-CRC images were rejected `unreadable_image`;
  - a 202-byte PNG that decodes to 1,000,000 pixels (at the test pixel limit) was processed.
- **Nesting (6):** 100,000-deep arrays, a cyclic page tree, a 3,000-level page tree and a self-reference failed `unreadable_pdf`. 20,000-deep dictionaries and a lying `/Count` were processed.
- **Compression bombs (4):** a 50 MB flate bomb, a double-flate bomb and many streams over the total failed `decompression_limit_exceeded`. A 20,000² image XObject (no text layer, so the page went to the image route) was rendered and processed within the sandbox limits.
- **Active content (1):** processed; nothing executed.
- **Hostile names (7):** 6 processed under generated names; a 5,000-character name was rejected `invalid_upload` (multipart header limit).

After the corpus, the worker was still running and processed a valid document. **Fix found here:** pypdf's structural limits (page-tree depth) had been reported as a decompression bomb; they are now `unreadable_pdf`.

### TB3 Document text ↔ prompt

| | Threat | Mitigation | Proved by |
|---|---|---|---|
| S | Fake system or assistant turns in the text | Text only inside a delimited data block; the user role carries no instructions; delimiter collisions are detected (AC-51) | `test_pipeline_unit.py::test_document_text_only_inside_data_block_and_user_has_no_instructions`, `::test_delimiter_collision_detected` |
| T | Injected instructions change values or statuses | Values must cite a verifiable excerpt on the page; validation and reconciliation are code (AC-52) | `test_pipeline_e2e.py::test_obedient_model_cannot_hide_a_discrepancy`, `::test_injected_control_fields_are_rejected`; `test_page_routes.py::test_injection_page_through_gemini_adapter`; held-out prompt-injection category (`docs/evaluation/heldout-report.md`) |
| I | Text asks the model to repeat other content | The model only sees one page of one document | `test_pipeline_e2e.py::test_consistent_shipment_end_to_end` (page-scoped requests, AC-20) |
| D | Text induces very long output | Maximum output tokens; a truncated answer is never accepted | `test_devpass2_fixes.py::test_a_truncated_answer_is_never_accepted_even_if_it_parses` |
| E | The model gains actions | No tools exist in the adapter; output only fills schema fields (AC-53) | `test_pipeline_e2e.py::test_injected_control_fields_are_rejected`; `test_unit_core.py::test_layer_imports` |

### TB4 Model output ↔ pipeline

| | Threat | Mitigation | Proved by |
|---|---|---|---|
| S | Output poses as a human confirmation | Review status is set only by the review API | `test_pipeline_e2e.py::test_ai_never_overwrites_a_human_confirmed_value` |
| T | Invalid or invented values | Schema validation, bounded retries, excerpt verification, `uncertain` when unverifiable (AC-21, AC-24) | `test_pipeline_e2e.py::test_persistently_invalid_output_fails_the_page_without_values`, `::test_excerpt_from_another_page_is_uncertain` |
| R | Unattributed AI values | Provider, model, version and prompt version on every field and call (AC-19) | `test_pipeline_e2e.py::test_consistent_shipment_end_to_end` |
| D | Retry loops | Fixed per-page and per-document budgets | `test_pipeline_e2e.py::test_persistently_invalid_output_fails_the_page_without_values` |
| E | Output changes statuses or approvals | No code path from output to statuses (AC-38) | `test_pipeline_e2e.py::test_injected_control_fields_are_rejected` |

### TB5 Backend ↔ Gemini API

| | Threat | Mitigation | Proved by |
|---|---|---|---|
| S | Endpoint spoofing | HTTPS base URL from config; no TLS override | Gap: configuration only, no test |
| T | The model silently changes behind the ID | Dated version checks per call and at start; jobs pause on change (ADR 0028) | `test_gemini.py::test_model_version_change_pauses_and_is_not_cached`; `test_model_versions.py::test_changed_version_blocks_that_model_only` |
| R | Calls not attributable | One ModelCall row and ledger entry per request | `test_adapters_gateway.py::test_success_records_provider_usage_and_no_content` |
| I | Inputs used for training or read by reviewers | Only synthetic or public documents are ever sent (§7) | Procedural control; see §7 |
| D | Rate limits, quota, outages | Limits from the shared ledger; backoff; breaker; pauses (docs/failure-modes.md) | `docs/failure-modes.md` rows 1–5 |

### TB6 Repository ↔ CI and dependencies

| | Threat | Mitigation | Proved by |
|---|---|---|---|
| S | Malicious or hijacked action | Every action pinned by full commit SHA | `test_ci_supply_chain.py::test_every_action_is_pinned_by_full_sha` |
| T | Tampered dependency or tool | Lockfiles with hashes (`uv.lock`, `package-lock.json`); `npm ci` and `uv sync --locked`; gitleaks binary verified by SHA-256 in CI | CI jobs `backend`, `frontend`, `secrets`; `make clean-clone-check` |
| I | Secrets in git history | gitleaks over full history locally (`make secrets-scan`, part of `make check`) and in CI | `make check`; CI job `secrets` |
| E | Over-privileged CI token | `contents: read` only; no persisted credentials; no secrets; no `pull_request_target` | `test_ci_supply_chain.py::test_token_is_read_only_and_never_persisted` |
| — | Known-vulnerable dependency | `make audit` (pip-audit on the hashed locked set, npm audit), CI job `audit` | 2026-12-09: Python 0 findings; npm 2 (dev only, under ESLint) fixed, then 0 |
| — | Licence violation (AGPL) | `make licences-check` in `make check` and CI | `test_licence_report.py::test_forbidden_or_unknown_licences_fail`, `::test_committed_report_is_current_and_clean` |
| — | Publishing a GPL-containing image | The Dockerfile is built and smoke-tested in CI only, never pushed (ADR 0026) | `test_ci_supply_chain.py::test_image_is_built_and_smoke_tested_but_never_pushed`, `::test_dockerfile_pins_bases_and_runs_unprivileged` |

### TB7 Process ↔ logs, audit, exports

| | Threat | Mitigation | Proved by |
|---|---|---|---|
| T | CSV formula injection | Cells starting with `= + - @` are escaped (AC-46) | `test_review_export.py::test_csv_cell_escaping`, `::test_csv_export_columns_rows_and_escaping` |
| I | Document text or the key in logs, audit or exports | Logs carry IDs and metadata only; a redaction filter; canary tests (AC-44, AC-61, AC-72) | `test_canary.py::test_no_secret_or_document_text_leaks`; `test_unit_core.py::test_redaction_filter_removes_secret_everywhere`; `test_review_export.py::test_page_text_never_in_logs_audit_or_export`; `test_page_routes.py::test_cached_content_never_reaches_logs_audit_or_exports` |
| D | Log or disk growth | Disk full is handled without orphan files (`docs/failure-modes.md` row 13) | `test_failure_modes.py::test_disk_full_while_upload_streams_returns_507_and_stores_nothing` |

### TB8 Repository ↔ the public recorded demo

| | Threat | Mitigation | Proved by |
|---|---|---|---|
| I | Real data, keys or held-out material in the demo | Built only from cached synthetic evaluation outputs (AC-50); DEV bundles plus four approved held-out bundles, all synthetic; no key in the build | `test_export_recorded_demo.py::test_reexporting_unchanged_inputs_is_byte_identical`; `frontend/src/test/recorded.test.ts`; gitleaks over the tree |
| T | The demo looks like live results | Every screen labelled "Recorded"; writes disabled with an explanation (AC-49) | `frontend/tests/recorded/demo.spec.ts` |
| I | The demo calls an API or a model | No request to `/api` or any other host (AC-48) | `frontend/tests/recorded/demo.spec.ts` |
| — | Publication itself | Needs explicit approval; not done | Procedural (CLAUDE.md rule 3) |

## 5. Uploads

Controls (ADR 0016; AC-01 to AC-08, AC-13):
- **Accepting a file:** magic-byte detection; a streaming size cap that never buffers the body; page, pixel and decompression limits.
- **Parsing:** a killable parser subprocess with a timeout and memory cap; encrypted PDFs rejected.
- **Storage:** UUID names outside any served directory, mode 0600, SHA-256 stored, `nosniff` on downloads.
- **Isolation:** one document's failure never affects another.
- **Phase 6 additions:** a full disk returns 507 and leaves no partial or orphan file; the hostile corpus in §4 TB2.

## 6. Secrets

- **Storage:** the key lives only in `.env` (gitignored). `.env.example` holds names only, which `test_security_defaults.py::test_env_example_holds_names_only_and_env_files_are_ignored` checks.
- **Never exposed:** the key is never printed, logged or returned. The redaction filter and canary tests are listed in TB7.
- **Scanning:** gitleaks runs over the working tree and full history in `make check` and in CI. Result on 2026-12-09: 109 commits, no leaks.
- **CI never needs the key:** integration tests do not run in CI, and the workflow uses no repository secrets (`test_ci_supply_chain.py`).

## 7. Data leakage and free-tier training

- **The risk:** the Gemini free tier may use inputs to improve Google's products, and human reviewers may read them.
- **The control:** only synthetic or public documents are ever sent (CLAUDE.md rule 6). The live upload screen states this, and every evaluation document is generated (`docs/data-card.md`).
- **No server-side storage:** `generateContent` is stateless. The Interactions API, which stores requests, is not used (ADR 0026).
- **Residual risk (gap):** the app cannot detect a real document. This is a user-responsibility control, documented in the README and the known limitations.

## 8. Supply chain

See TB6. In summary:
- **Lockfiles:** pinned and hashed.
- **Before any install:** approval plus a licence check (CLAUDE.md rule 11).
- **Licences:** `docs/licences.md` covers 333 packages, with none AGPL or unknown.
- **Vulnerabilities:** `make audit`.
- **CI:** actions pinned by SHA, read-only token, gitleaks with a verified checksum.
- **Images:** built in CI only and never published.
- **No CDN:** fonts and icons are vendored or installed from npm, with no requests to a CDN at runtime.

## 9. Integrity of evaluation results

- **The record:** the manifest hashes and the pre-registration were frozen and tagged before the held-out run (`prereg-freeze-v1`, `prereg-freeze-v1.1`), and the held-out set was run once. Since then the tagged files are a historical record (CLAUDE.md rule 14).
- **Tests:**
  - `test_prereg_freeze.py::test_every_file_in_the_tagged_commit_hashes_as_recorded`
  - `::test_the_deviation_log_is_append_only_since_the_tag_in_force`
  - `test_eval_guard.py::test_heldout_refused_without_full_manifest_hash`

## 10. Gaps and residual risks

1. **No authentication.** Anyone with access to the local machine's loopback can use the API (ADR 0023). Binding to `0.0.0.0` (as in the container) exposes it; the Docker note says to publish the port on `127.0.0.1` only.
2. **Real documents cannot be detected** before they are sent to the free-tier API (§7).
3. **Parser memory cap on macOS** is polled, not enforced by the OS ([limitations.md](limitations.md)).
4. **TLS and endpoint configuration** have no test; a wrong `GEMINI_BASE_URL` is trusted.
5. **The Docker image is checked only in CI.** CI runs on every push and pull request. Run #27 (commit `ae409ef`, 2026-12-09) was the first with every Phase 6 job, and all passed: backend, frontend, audit, gitleaks, and the Docker build and smoke test. The image is never run on the development Mac and never published, so the smoke test in CI is its only check.
6. **Dependency advisories** are checked on each CI run and when `make audit` runs, not between runs; enabling Dependabot alerts needs approval (ADR 0022).
