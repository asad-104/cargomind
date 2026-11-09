# ADR 0023 — Single-user reviewer identity without authentication

**Status:** Accepted

## Context
Review actions must carry a reviewer identity for the audit trail. v1 is a single-user local app, and building authentication is out of scope.

## Decision
- The reviewer enters or selects a name in the app. It is stored locally per browser and sent with every review action.
- The API rejects review actions without a non-empty name (HTTP 422).
- The name is recorded in ReviewAction and AuditEvent as entered. It is **not authenticated**.
- This limitation is stated in the README, the threat model and the UI (a small "unverified identity" note next to the name).
- The API binds to `127.0.0.1` only by default.

## Alternatives considered
- **Local accounts with passwords:** adds auth scope not requested for v1.
- **OS username:** not available to the browser and equally unverified.

## Consequences
- Audit entries are attributable but not non-repudiable. Multi-user deployment would require a new ADR adding authentication.
