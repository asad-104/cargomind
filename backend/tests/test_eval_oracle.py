"""Oracle check on dev (Phase 4a step 2): ground-truth values through the production
normalization, validation, reconciliation and exceptions give F1 = 1.0 on every bundle."""

from __future__ import annotations

import pytest

from eval import oracle

pytestmark = pytest.mark.unit


def test_oracle_f1_is_one_on_every_dev_bundle() -> None:
    rows = oracle.run("dev")
    assert len(rows) == 20
    for bundle_id, cats, score, predicted, truth in rows:
        assert predicted == truth, bundle_id
        assert score.f1 == 1.0
        if "clean" in cats or "near_miss" in cats:
            assert score.fp == 0 and not predicted


def test_mapping_table_covers_every_rule_and_no_other_source() -> None:
    from cargomind.pipeline.validation import RULES
    from eval.keys import RULE_TO_KEY

    assert set(RULE_TO_KEY) == set(RULES)
    assert len(set(RULE_TO_KEY.values())) == len(RULE_TO_KEY)  # one owner per key type
