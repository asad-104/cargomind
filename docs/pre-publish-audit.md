# CargoMind — Pre-publication audit

An audit of what is public, done after the repository was made public and the recorded demo went live. Checked on 2026-12-10 against `origin/main` at `ae409ef`, the `gh-pages` branch at `7bccb6e`, and the repository settings read through the GitHub API. No model was called, and nothing was downloaded or installed.

**Summary:**
- **Nothing sensitive was found:** no secret, key, `.env` file, personal data or held-out scratch file, in the tree, the history or the deployed site.
- **One deployed defect:** a broken favicon link. It is fixed in source and goes live at the next deploy.
- **Stale or wrong wording** in the README and docs was corrected ([claims.md](claims.md) §5).
- **Settings changes are recommended** (§4). Only the repository owner can make them.

## 1. The deployed site (`gh-pages`)

**What is deployed:** one commit, `7bccb6e` "Recorded no-key demo, built from ae409ef", holding 1,444 files:

| Path | Files | What |
|---|---|---|
| `index.html`, `404.html` | 2 | The app shell. They are identical, so deep links load the app. |
| `.nojekyll`, `favicon.svg` | 2 | |
| `assets/index-*.js`, `assets/index-*.css` | 2 | The app bundle, 568,918 bytes of JS, minified |
| `assets/*.woff2` | 2 | Self-hosted Inter (OFL) |
| `assets/dev-02-doc3-p1-*.png` | 1 | The Home product shot (a DEV synthetic page) |
| `recorded/index.json`, `recorded/manifest.json` | 2 | The recorded-data index |
| `recorded/r/*` | 1,433 | 1,363 JSON responses, 64 page images and 6 CSV exports (stored as `.bin`) |

**Checks:**
- **The recorded data is the committed snapshot.** `recorded/` is byte-identical to `frontend/recorded/public/recorded` at `ae409ef`. It holds the DEV bundles dev-02 and dev-08 and the held-out bundles ho-04, ho-09, ho-11 and ho-20, all synthetic and all approved for the demo.
- **No API or model calls.** The JS contains no `/api/v1` path, no `generativelanguage` URL and no other model endpoint. Its only URLs are library constants (react.dev, reactrouter, w3.org, a localhost string inside the router).
- **No secrets.** There is no key-like string (`AIza…`, `ghp_`, `gho_`, private-key headers) in any file.
- **No source maps.** There is no `*.map` file and no `sourceMappingURL` comment.
- **No personal data.** There is no email address, phone, fax or local file path (`/Users/…`). The audit actors in the data are `pipeline`, `system`, `user` and `recorded-demo-export`. The reviewer names are fixture names.
- **Defect, fixed:** `index.html` linked `/favicon.svg` from the domain root, which is a 404 under `/cargomind/`. `frontend/index.html` now uses `%BASE_URL%favicon.svg`, and the demo build was checked. The fix goes live at the next deploy.

**How the site was published:** the author built it from `ae409ef` and pushed it to `gh-pages` by hand. To make the site reproducible from source, the `pages` workflow (`.github/workflows/pages.yml`, manual only) now builds and deploys it. Switching to it needs a settings change; see [runbook.md](runbook.md) §9 "Deploying the demo".

## 2. History and tree

**Scope:** all 114 commits on `main`, both freeze tags, and 3,969 paths that ever existed. 3,664 unique blobs were searched, as well as the working tree.

| Check | Result |
|---|---|
| Commit identities | Every author and committer is `Asad Kanth <193746454+asad-104@users.noreply.github.com>`. The tagger of `prereg-freeze-v1` and `-v1.1` is the same. Every commit carries the `Co-Authored-By: Claude …` trailer. |
| Email addresses in content | Only the noreply address. The only other match is a false positive (`review-inspector-light-1440@2x.png`). |
| Phone numbers, street addresses, other names | None that are real. The addresses and party names in the synthetic documents and fixtures are generated (`eval/`, `backend/tests/helpers/`). |
| `.env` and key files | Only `.env.example`, which has no values, has ever been committed. There is no `.pem`, `.key`, credentials file or token. |
| Key-like strings | None: no `AIza…`, no `gh[pousr]_…` and no private-key blocks. gitleaks also runs over full history in CI and in `make check`. |
| Databases, logs, run caches | None committed: no `*.db`, no `eval/runs/`, no `data/`. |
| Held-out scratch files | None. The held-out bundles exist only as the generated `eval/datasets/heldout/` (hashed in the pre-registration) and the four approved demo bundles. |
| Reference screenshots, design-kit files | None. The images outside test baselines are the README `assets/` (our banner SVGs and demo screenshots) and the demo page images. |
| Career, CV or job-search wording | None in code, docs or commit messages. The words "career" and "recruiter" appear only in `CLAUDE.md` rule 8, the rule that forbids such text. "resume" occurs only as in "resume a paused job". |

**Findings left as they are:**
- **The `CLAUDE.md` rule 8 wording** (it names career and recruiter text in order to forbid it) is public. This is the author's call: keep it, or reword it as "project material only".
- **Commit `896176b`'s message** says the hostile corpus has 50 cases. It has 49. History is not rewritten; the docs say 49, and a test now pins that number to the corpus.
- **ADR 0022, line 24** says no remote exists until approved. This is true of when it was written; accepted ADRs are not edited (rule 12).

## 3. Workflows

| Check | `ci.yml` | `pages.yml` (new) |
|---|---|---|
| Triggers | `push`, `pull_request` | `workflow_dispatch` only |
| `pull_request_target` or `workflow_run` | No | No |
| Secrets used | None | None |
| Token permissions | `contents: read` (top level) | `contents: read`; only the deploy job has `pages: write` and `id-token: write` |
| Actions pinned by commit SHA | Yes, with a version comment | Yes, with a version comment |
| `persist-credentials: false` on checkout | Yes | Yes |
| Runs project code with write permission | No | No: the deploy job checks nothing out and runs only `actions/deploy-pages` |
| Enforced by | `backend/tests/test_ci_supply_chain.py` | Same file, including `test_pages_deploy_is_manual_and_the_writing_job_runs_no_project_code` |

**Fork pull requests cannot reach secrets.** There are no repository secrets (0 secrets, 0 variables). Workflows on `pull_request` from forks get a read-only token and no secrets. There is no `pull_request_target`.

### CI failures in runs #22–#25

| Run | Commit | Failed step | Cause | Fixed in |
|---|---|---|---|---|
| #22, #23, #24 | `22fb110`, `8f14d00`, `147ee11` | frontend: "Motion, layout-shift and reduced-motion checks" | The drawer-reversal test asserted on elapsed time. On the slower CI runner, the frames arrived later than the time window allowed. | `dd96fca`: the test checks the drawer's position instead of time |
| #25 | `1881507` | frontend: the same step | The command became `npx playwright test --project chromium tests/visual/motion.spec.ts`. `--project` takes several values, so the spec path was read as a project name: `Project(s) "tests/visual/motion.spec.ts" not found`. | `896176b`: `--project=chromium` |

- **Run #26** (`a512dc2`) was cancelled by the concurrency group when the next push arrived.
- **Run #27** (`ae409ef`) is the first run with both fixes. Every job passed: backend, frontend, audit, Docker build and smoke test, and gitleaks.

## 4. Repository settings (owner action recommended)

Read through the API on 2026-12-10.

| Setting | Now | Recommendation |
|---|---|---|
| Default workflow token | Read-only, cannot approve pull requests | Keep |
| Fork pull request approval | First-time contributors | **Require approval for all outside contributors** |
| Require actions pinned to a full SHA | Off | **Turn on.** Both workflows already comply, and a test enforces it. |
| Allowed actions | All | Optional: restrict to GitHub-owned actions plus the pinned ones in use |
| Branch protection on `main` | None | **Protect `main`:** require the `ci` checks and block force-pushes and deletion |
| Dependabot alerts | Off | **Turn on** (alerts only; this is not Dependabot updates) |
| Secret scanning and push protection | Off | **Turn on.** Both are free for public repositories. |
| `github-pages` environment | Deploys only from `gh-pages` | Add `main` when switching Pages to the workflow (runbook §9) |
| Pages source | Branch `gh-pages`, HTTPS enforced | Switch to "GitHub Actions" when ready |
| Wiki | Off | Keep |

## 5. Fixes made in this audit

- **Favicon path** in the deployed shell: fixed in `frontend/index.html`.
- **The demo is reproducible from source:** `.github/workflows/pages.yml`, manual only, least privilege, pinned, and tested in `test_ci_supply_chain.py`.
- **Stale CI wording.** The Phase 6 docs said CI had never run; it has run on every push since November. Corrected in `threat-model.md` (gaps 5 and 6), `limitations.md`, `architecture.md` and `runbook.md`.
- **Hostile corpus size:** "50 cases" → 49, pinned by `test_docs_references.py`.
- **README claims** checked and corrected; every change is listed in [claims.md](claims.md) §5.
- **Self-contained browser tests.** Every Playwright test now starts from a fresh seeded or empty backend (a reset helper restores both before each test), so no screenshot depends on another test's writes. See runbook §3.
- **Focus after the last exception closes.** The full browser run found focus falling to `<body>` under load. Focus now moves to the selected status filter (`ExceptionsView.tsx`), and `keyboard-flow.spec.ts` asserts it.
- **Linux quick start:** `make setup PYTHON=python3.12`. The interpreter path was hard-coded to Homebrew.
