# CargoMind task runner. Run from the repository root.
# Python comes only from uv (Homebrew python3.12); never the system python3.

SHELL := /bin/bash
export UV_PYTHON_DOWNLOADS := never
UV := uv
BACKEND := backend
RUN := $(UV) run --project $(BACKEND) --frozen
export PYTHONPATH := $(CURDIR)/$(BACKEND)/src

.PHONY: help setup dev test test-all lint format typecheck migrate reset-db backup-db secrets-scan check clean-clone-check \
	backend-test-all frontend-setup frontend-dev frontend-test frontend-lint frontend-typecheck frontend-build \
	frontend-visual frontend-motion demo-export demo-build demo-preview demo-test \
	audit licences licences-check perf-frames ac-coverage ac-coverage-check
FRONTEND := frontend
NPM := npm --prefix $(FRONTEND)

help:
	@echo "setup      install the locked backend environment"
	@echo "dev        migrate, then run the API on 127.0.0.1:8000 (CARGOMIND_RELOAD=1 for reload)"
	@echo "test       fast test tier (excludes slow and integration)"
	@echo "frontend-dev     Vite dev server (gallery at http://127.0.0.1:5173/design)"
	@echo "frontend-visual  Playwright visual tests of the /design gallery"
	@echo "test-all   all tests except integration (real-API tests need approval)"
	@echo "lint       ruff lint + format check"
	@echo "format     ruff format + autofix"
	@echo "typecheck  mypy (strict for src/)"
	@echo "migrate    alembic upgrade head"
	@echo "reset-db   delete DB, uploads and temp files (requires CONFIRM=yes)"
	@echo "backup-db  online SQLite backup to data/backups/"
	@echo "secrets-scan  gitleaks over full git history and the working tree"
	@echo "check      lint + typecheck + test + licences-check + secrets-scan"
	@echo "audit      vulnerability audit: pip-audit (locked backend set) + npm audit (network)"
	@echo "licences   regenerate docs/licences.md; licences-check verifies policy and freshness"
	@echo "demo-export / demo-build / demo-preview / demo-test  recorded no-key demo (static, not deployed)"
	@echo "clean-clone-check  fresh git clone of HEAD in /tmp/cargomind-clean-clone-check: setup + check, then delete it"

# PYTHON: the interpreter uv builds the environment from (Homebrew 3.12 on the development Mac;
# on Linux, e.g. make setup PYTHON=python3.12). uv never downloads one (UV_PYTHON_DOWNLOADS=never).
PYTHON ?= /opt/homebrew/bin/python3.12

setup: frontend-setup
	$(UV) sync --project $(BACKEND) --locked --python $(PYTHON)

# --- Frontend (React + TypeScript + Vite; Phase 5a) ---
frontend-setup:
	$(NPM) ci --no-audit --no-fund

frontend-dev:
	$(NPM) run dev

frontend-test:
	$(NPM) run test

frontend-lint:
	$(NPM) run lint

frontend-typecheck:
	$(NPM) run typecheck

frontend-build:
	$(NPM) run build

# --- Recorded no-key demo (AC-48 to AC-50, ADR 0042) ---
# demo-export: rewrite frontend/recorded/ from recorded evaluation runs (eval/runs, local only;
#   no network, no model). The snapshot is committed, so demo-build works from a clean clone.
# demo-build: static GitHub Pages site in frontend/dist-recorded (base DEMO_BASE, default
#   /cargomind/). Build only: nothing is deployed.
# demo-preview: serve the built demo at http://127.0.0.1:4173/cargomind/
# demo-test: Playwright checks of the built demo (no request to /api or any model, labels,
#   disabled writes, layout shift, light and dark screenshots).
demo-export:
	PYTHONPATH=$(BACKEND)/src $(BACKEND)/.venv/bin/python $(BACKEND)/scripts/export_recorded_demo.py

demo-build:
	$(NPM) run build:recorded

demo-preview:
	$(NPM) run preview:recorded

demo-test: demo-build
	cd $(FRONTEND) && npx playwright test --config playwright.recorded.config.ts

# Playwright screenshots of the /design gallery, the app shell and Home against
# frontend/visual-baseline (Chromium only), plus the motion checks. Home tests start a scratch
# backend on an empty temporary database with no model API key (playwright.config.ts).
# Baselines are rendered on macOS, so screenshot comparison is local.
frontend-visual:
	$(NPM) run visual

# Platform-independent Playwright checks only (CLS, reduced motion, reversibility, View
# Transitions): run in CI, where Linux font rasterisation differs from the macOS baselines.
frontend-motion:
	cd $(FRONTEND) && CARGOMIND_E2E_BACKEND=0 npx playwright test --project=chromium tests/visual/motion.spec.ts

# Frame timings of the motion checks in Chromium and WebKit (headless, local), written to
# docs/performance/ui-frames-<UTC date>.json and cited by docs/performance.md.
PERF_DAY = $(shell date -u +%Y-%m-%d)
perf-frames:
	cd $(FRONTEND) && CARGOMIND_E2E_BACKEND=0 CARGOMIND_PW_RUN=perf-$(PERF_DAY) \
		npx playwright test tests/visual/motion.spec.ts
	cd $(FRONTEND) && node scripts/frame-summary.mjs \
		playwright-results/run-perf-$(PERF_DAY)/results.json ../docs/performance/ui-frames-$(PERF_DAY).json

dev: migrate
	$(RUN) python -m cargomind

test:
	cd $(BACKEND) && $(UV) run --frozen pytest -m "not slow and not integration"

test-all: backend-test-all frontend-test frontend-visual demo-test

backend-test-all:
	cd $(BACKEND) && $(UV) run --frozen pytest -m "not integration"

# eval/ (generator, baseline, runner) is linted and type-checked with the backend config.
lint:
	cd $(BACKEND) && $(UV) run --frozen ruff check . && $(UV) run --frozen ruff format --check .
	cd $(BACKEND) && $(UV) run --frozen ruff check --config pyproject.toml ../eval \
		&& $(UV) run --frozen ruff format --config pyproject.toml --check ../eval

format:
	cd $(BACKEND) && $(UV) run --frozen ruff format . && $(UV) run --frozen ruff check --fix .
	cd $(BACKEND) && $(UV) run --frozen ruff format --config pyproject.toml ../eval

typecheck:
	cd $(BACKEND) && $(UV) run --frozen mypy src tests
	cd $(BACKEND) && $(UV) run --frozen mypy ../eval

migrate:
	$(RUN) alembic -c $(BACKEND)/alembic.ini upgrade head

reset-db:
	@if [ "$(CONFIRM)" != "yes" ]; then \
		echo "This deletes the database, uploaded files and temp files (backups are kept)."; \
		echo "Run: make reset-db CONFIRM=yes"; exit 2; fi
	$(RUN) python -m cargomind.cli reset-db --yes
	$(MAKE) migrate

backup-db:
	$(RUN) python -m cargomind.cli backup-db

# Vulnerability audit of the locked dependency sets. Sends package names and versions only
# (PyPI vulnerability API, npm registry); never source or data. Network, so not in `check`.
AUDIT_REQ := $(or $(TMPDIR),/tmp)/cargomind-audit-requirements.txt
audit:
	cd $(BACKEND) && $(UV) export --frozen --all-groups --no-emit-project --no-header -o $(AUDIT_REQ) >/dev/null
	cd $(BACKEND) && $(UV) run --frozen pip-audit -r $(AUDIT_REQ) --require-hashes --disable-pip --progress-spinner off
	rm -f $(AUDIT_REQ)
	$(NPM) audit --audit-level=low

# Licence report (docs/licences.md) and policy check: no AGPL/GPL/SSPL, no unknown licences.
licences:
	$(RUN) python $(BACKEND)/scripts/licence_report.py

licences-check:
	$(RUN) python $(BACKEND)/scripts/licence_report.py --check

# Acceptance-criteria coverage (docs/ac-coverage.md) from the AC citations in the tests.
ac-coverage:
	$(RUN) python $(BACKEND)/scripts/ac_coverage.py

ac-coverage-check:
	$(RUN) python $(BACKEND)/scripts/ac_coverage.py --check

secrets-scan:
	gitleaks git . --no-banner --redact
	gitleaks dir . --no-banner --redact

check: lint typecheck test licences-check ac-coverage-check frontend-lint frontend-typecheck frontend-test frontend-build secrets-scan

# Proves the committed tree is complete: ignored or uncommitted files are absent in the clone.
# Fixed literal path (approved); PYTHONPATH is cleared so nothing resolves to this working tree.
clean-clone-check:
	rm -rf /tmp/cargomind-clean-clone-check
	git clone --quiet --no-hardlinks "$(CURDIR)" /tmp/cargomind-clean-clone-check
	env -u PYTHONPATH $(MAKE) --no-print-directory -C /tmp/cargomind-clean-clone-check setup check \
		|| { rm -rf /tmp/cargomind-clean-clone-check; exit 1; }
	rm -rf /tmp/cargomind-clean-clone-check
