"""Evaluation dataset generator (pre-registration §4). Dev split only: held-out bundles are
never opened by tests; only the manifest's metadata (split, template families) is read."""

from __future__ import annotations

import io

import pytest
from pypdf import PdfReader

from cargomind.pipeline.classification import classify
from eval.generator import plant
from eval.generator.build import DEFAULT_SEED, Bundle, _dump, generate
from eval.generator.templates import DEV_FAMILIES

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def dev() -> list[Bundle]:
    return generate(DEFAULT_SEED, ("dev",))["dev"]


def test_same_seed_gives_byte_identical_files_and_truth(dev: list[Bundle]) -> None:
    again = generate(DEFAULT_SEED, ("dev",))["dev"]
    assert [b.bundle_id for b in again] == [b.bundle_id for b in dev]
    for a, b in zip(dev, again, strict=True):
        assert a.files == b.files
        assert _dump(a.truth) == _dump(b.truth)


def test_other_seed_differs(dev: list[Bundle]) -> None:
    other = generate(DEFAULT_SEED + 1, ("dev",))["dev"]
    assert any(a.files != b.files for a, b in zip(dev, other, strict=True))


def test_dev_split_shape(dev: list[Bundle]) -> None:
    assert len(dev) == 20
    cats = [c for b in dev for c in b.truth["categories"]]
    for c in plant.CATEGORIES:
        assert c in cats, c
    assert sum(plant.CLEAN in b.truth["categories"] for b in dev) == 4  # 20%
    for b in dev:
        assert 3 <= len(b.truth["documents"]) <= 6
        for d in b.truth["documents"]:
            assert d["family"] in DEV_FAMILIES
            assert 1 <= d["pages"] <= 3


def test_clean_and_near_miss_have_no_keys_error_bundles_have_keys(dev: list[Bundle]) -> None:
    for b in dev:
        cats = b.truth["categories"]
        if plant.CLEAN in cats or plant.NEAR_MISS in cats:
            assert b.truth["discrepancies"] == []
        else:
            assert b.truth["discrepancies"]


def test_text_layer_contains_every_truth_value_and_rules_classify(dev: list[Bundle]) -> None:
    for b in dev:
        for d in b.truth["documents"]:
            reader = PdfReader(io.BytesIO(b.files[d["file"]]))
            texts = [p.extract_text() for p in reader.pages]
            assert len(texts) == d["pages"]
            if d["scanned"]:
                assert not "".join(texts).strip()  # image only
                continue
            for field in d["fields"]:
                assert field["value"] in texts[field["page"] - 1], (b.bundle_id, field)
            assert classify(texts).doc_type is not None
            assert classify(texts).doc_type.value == d["doc_type"]  # type: ignore[union-attr]
