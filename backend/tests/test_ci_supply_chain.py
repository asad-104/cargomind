"""CI and container supply-chain rules (ADR 0022, ADR 0026; Phase 6 A.5 and C).

Text checks of .github/workflows/*.yml and the Dockerfile, so they hold locally before any
CI run: every action pinned by a full commit SHA, least-privilege token, no persisted
credentials, no secrets, and an image that is built and smoke-tested but never pushed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
DOCKERFILE = ROOT / "Dockerfile"


def test_workflows_exist() -> None:
    assert WORKFLOWS, "no workflow files"


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda p: p.name)
def test_every_action_is_pinned_by_full_sha(workflow: Path) -> None:
    uses = re.findall(r"^\s*-?\s*uses:\s*(\S+)(.*)$", workflow.read_text(), flags=re.M)
    assert uses
    for ref, comment in uses:
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", ref), f"not SHA-pinned: {ref}"
        assert re.search(r"#\s*v\d", comment), f"no version comment for {ref}"


# The only write permission anywhere: the Pages deploy job (pages.yml), checked below.
PAGES_DEPLOY_PERMISSIONS = "    permissions:\n      pages: write\n      id-token: write\n"


@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda p: p.name)
def test_token_is_read_only_and_never_persisted(workflow: Path) -> None:
    text = workflow.read_text()
    if workflow.name == "pages.yml":
        assert text.count(PAGES_DEPLOY_PERMISSIONS) == 1
        text = text.replace(PAGES_DEPLOY_PERMISSIONS, "")
    assert re.search(r"^permissions:\n  contents: read\n(?!  \w)", text, flags=re.M), (
        "top-level permissions must be exactly `contents: read`"
    )
    assert not re.search(r"^[ \t]+permissions:", text, flags=re.M), "no job may widen permissions"
    assert "write" not in re.findall(r"permissions:[^\n]*", text)
    checkouts = len(re.findall(r"uses: actions/checkout@", text))
    assert checkouts == text.count("persist-credentials: false"), "a checkout persists the token"
    assert "${{ secrets" not in text, "CI needs no secrets (integration tests never run in CI)"
    assert "pull_request_target" not in text


def test_pages_deploy_is_manual_and_the_writing_job_runs_no_project_code() -> None:
    """Pages may only be deployed by hand, and the job that can write checks out nothing."""
    text = (ROOT / ".github" / "workflows" / "pages.yml").read_text()
    triggers = re.search(r"^on:\n((?:  .*\n)+)", text, flags=re.M)
    assert triggers and triggers.group(1).strip() == "workflow_dispatch:", "manual dispatch only"
    deploy = text.split("\n  deploy:\n", 1)[1]
    assert "needs: build" in deploy and "name: github-pages" in deploy
    assert "actions/checkout" not in deploy and "run:" not in deploy
    assert re.findall(r"uses: (\S+)@", deploy) == ["actions/deploy-pages"]
    assert "npm run build:recorded" in text and "*.map" in text


def test_image_is_built_and_smoke_tested_but_never_pushed() -> None:
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    assert "docker build" in ci and "Smoke test" in ci
    for forbidden in ("docker push", "docker login", "--push", "ghcr.io/", "docker.io/"):
        assert forbidden not in ci, forbidden


def test_dockerfile_pins_bases_and_runs_unprivileged() -> None:
    text = DOCKERFILE.read_text()
    froms = re.findall(r"^FROM\s+(\S+)", text, flags=re.M)
    assert froms and all(re.search(r"@sha256:[0-9a-f]{64}$", f) for f in froms), froms
    assert re.search(r"^USER\s+cargomind$", text, flags=re.M)
    assert "uv sync --locked --no-dev" in text
    assert "NEVER pushed" in text
    for secret in ("GEMINI_API_KEY=", "MISTRAL_API_KEY=", "COPY .env", "ADD "):
        assert secret not in text, secret
    ignore = (ROOT / ".dockerignore").read_text().splitlines()
    assert ignore[ignore.index("*") if "*" in ignore else -1] == "*", ".dockerignore must deny all"
    assert ".env" in ignore
