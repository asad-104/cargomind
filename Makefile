# CargoMind task runner. Run from the repository root.
# Python comes only from uv (Homebrew python3.12); never the system python3.

SHELL := /bin/bash
export UV_PYTHON_DOWNLOADS := never
UV := uv
BACKEND := backend
RUN := $(UV) run --project $(BACKEND) --frozen
export PYTHONPATH := $(CURDIR)/$(BACKEND)/src

.PHONY: help setup dev test test-all lint format typecheck migrate reset-db backup-db secrets-scan check clean-clone-check

help:
	@echo "setup      install the locked backend environment"
	@echo "dev        migrate, then run the API on 127.0.0.1:8000 (CARGOMIND_RELOAD=1 for reload)"
	@echo "test       fast test tier (excludes slow and integration)"
	@echo "test-all   all tests except integration (real-API tests need approval)"
	@echo "lint       ruff lint + format check"
	@echo "format     ruff format + autofix"
	@echo "typecheck  mypy (strict for src/)"
	@echo "migrate    alembic upgrade head"
	@echo "reset-db   delete DB, uploads and temp files (requires CONFIRM=yes)"
	@echo "backup-db  online SQLite backup to data/backups/"
	@echo "secrets-scan  gitleaks over full git history and the working tree"
	@echo "check      lint + typecheck + test + secrets-scan"
	@echo "clean-clone-check  fresh git clone of HEAD in /tmp/cargomind-clean-clone-check: setup + check, then delete it"

setup:
	$(UV) sync --project $(BACKEND) --locked --python /opt/homebrew/bin/python3.12

dev: migrate
	$(RUN) python -m cargomind

test:
	cd $(BACKEND) && $(UV) run --frozen pytest -m "not slow and not integration"

test-all:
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

secrets-scan:
	gitleaks git . --no-banner --redact
	gitleaks dir . --no-banner --redact

check: lint typecheck test secrets-scan

# Proves the committed tree is complete: ignored or uncommitted files are absent in the clone.
# Fixed literal path (approved); PYTHONPATH is cleared so nothing resolves to this working tree.
clean-clone-check:
	rm -rf /tmp/cargomind-clean-clone-check
	git clone --quiet --no-hardlinks "$(CURDIR)" /tmp/cargomind-clean-clone-check
	env -u PYTHONPATH $(MAKE) --no-print-directory -C /tmp/cargomind-clean-clone-check setup check \
		|| { rm -rf /tmp/cargomind-clean-clone-check; exit 1; }
	rm -rf /tmp/cargomind-clean-clone-check
