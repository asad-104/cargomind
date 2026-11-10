"""Model-call budget policy as pure functions (ADR 0014).

The policy only answers questions; callers keep the counters.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BudgetPolicy:
    classification_calls_per_document: int = 1
    attempts_per_page: int = 3  # 1 + 2 retries on invalid output
    hard_cap_per_document: int = 40

    def document_cap(self, pages: int) -> int:
        return min(
            self.attempts_per_page * pages + self.classification_calls_per_document,
            self.hard_cap_per_document,
        )


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str | None = None


def may_classify(
    policy: BudgetPolicy, classification_calls: int, document_calls: int, pages: int
) -> Decision:
    if classification_calls >= policy.classification_calls_per_document:
        return Decision(False, "classification budget exhausted")
    if document_calls >= policy.document_cap(pages):
        return Decision(False, "document call budget exhausted")
    return Decision(True)


def may_extract(
    policy: BudgetPolicy, page_attempts: int, document_calls: int, pages: int
) -> Decision:
    if page_attempts >= policy.attempts_per_page:
        return Decision(False, f"page attempt budget exhausted ({policy.attempts_per_page})")
    if document_calls >= policy.document_cap(pages):
        return Decision(False, f"document call budget exhausted ({policy.document_cap(pages)})")
    return Decision(True)


def retryable(error_kind: str) -> bool:
    """Which failures of a single extraction attempt may be retried within the page budget."""
    return error_kind in {"invalid_json", "schema_invalid", "timeout", "server_error"}
