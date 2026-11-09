# ADR 0022 — CI, supply chain and secret scanning

**Status:** Accepted

## Context
Docker is never run on the development Mac. Publishing requires approval. Secrets must never be committed.

## Decision
- GitHub Actions workflows, with every third-party action pinned by full commit SHA.
- `permissions:` set to least privilege (`contents: read` by default).
- Jobs: backend lint, types and tests (fast tier); frontend lint, types and tests; licence check; Dockerfile build (build only, no push) in CI; gitleaks.
- Locally, gitleaks 8.30.1 is installed:
  - `gitleaks dir .` scans the working tree before commits
  - `gitleaks git .` scans full history before anything is published
- Dependabot or similar is configured only after the repo is public and with approval.
- No secrets are needed in CI: integration tests needing the Mistral key never run in CI.

## Alternatives considered
- **Version tags for actions:** mutable; SHA pinning prevents tag hijacking.
- **Running Docker locally:** forbidden on this machine.

## Consequences
- Pinned SHAs need periodic manual updates.
- No remote exists until approved; CI runs start in Phase 7 or when a remote is approved.
