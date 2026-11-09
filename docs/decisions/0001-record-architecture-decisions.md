# ADR 0001 — Record architecture decisions

**Status:** Accepted

## Context
CargoMind makes many design choices (storage, queue, model use, evaluation) that must be traceable and reviewable. CLAUDE.md requires ADRs in `docs/decisions/`.

## Decision
Record each significant decision as a Markdown ADR in `docs/decisions/`, numbered `NNNN-kebab-title.md`, with sections Status, Context, Decision, Alternatives considered, Consequences. Status is one of Proposed, Accepted, Superseded by NNNN, or Deprecated. An accepted ADR is not rewritten. A change of decision creates a new ADR that supersedes it. ADRs that depend on facts not yet confirmed stay Proposed and list the open facts.

## Alternatives considered
- **Wiki or issue tracker:** separated from the code and not versioned with it.
- **Comments in code only:** no place to record rejected alternatives.
- **No records:** decisions become unreviewable.

## Consequences
- Every decision has a stable reference that specs and code can cite.
- There is a small writing overhead per decision.
- Proposed ADRs make outstanding external dependencies visible.
