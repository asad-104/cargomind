# ADR 0020 — Python tooling and task runner

**Status:** Accepted

## Context
The system `python3` is 3.9. Python 3.12.15 is available at `/opt/homebrew/bin/python3.12`. Dependencies must be pinned, with one-command setup. Disk space is limited (~18 GB free).

## Decision
- **uv** manages the backend environment and lockfile (`uv.lock` committed), with `requires-python >= 3.12`. uv is installed via Homebrew in Phase 2 after approval and a disk check.
- **ruff** for linting and formatting; **mypy** (strict on `pipeline`, standard elsewhere); **pytest** with markers `slow` and `integration`. Integration tests are deselected by default.
- A **Makefile** provides `setup`, `dev`, `test`, `test-slow`, `lint`, `typecheck`, `fmt`, `eval-estimate` and `clean`. Targets never call `python3`, only uv-managed 3.12.
- Licences of all dependencies must be permissive or LGPL-compatible; a check runs in CI.

## Alternatives considered
- **venv + pip + pip-tools:** works with no extra tool, but has weaker locking and is slower.
- **Poetry:** heavier, no advantage here.
- **just / nox as task runner:** an extra install; make is preinstalled.
- **pyright:** a Node dependency on the Python side.

## Consequences
- One extra tool (uv), small.
- Setup is `make setup` once uv is installed.
