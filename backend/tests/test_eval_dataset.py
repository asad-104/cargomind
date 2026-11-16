"""The committed evaluation dataset (eval/datasets): dev bundles equal a fresh generation
and the manifest; held-out bundles are checked through manifest metadata only (their files
are never opened by tests)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from eval.generator.build import DEFAULT_SEED, Bundle, _dump, _sha, generate
from eval.generator.templates import DEV_FAMILIES, HELDOUT_FAMILIES

pytestmark = pytest.mark.unit
DATASETS = Path(__file__).resolve().parents[2] / "eval" / "datasets"


@pytest.fixture(scope="module")
def dev() -> list[Bundle]:
    return generate(DEFAULT_SEED, ("dev",))["dev"]


def test_committed_dev_matches_generator_and_manifest(dev: list[Bundle]) -> None:
    manifest = json.loads((DATASETS / "manifest.json").read_text())
    assert manifest["seed"] == DEFAULT_SEED
    assert manifest["template_families"] == {
        "dev": list(DEV_FAMILIES),
        "heldout": list(HELDOUT_FAMILIES),
    }
    for b in dev:
        entry = manifest["bundles"][b.bundle_id]
        assert entry["split"] == "dev"
        assert entry["files"] == {n: _sha(data) for n, data in sorted(b.files.items())}
        assert entry["truth_sha256"] == _sha(_dump(b.truth))
        folder = DATASETS / "dev" / b.bundle_id
        for name, data in b.files.items():
            assert (folder / name).read_bytes() == data
        assert (folder / "truth.json").read_bytes() == _dump(b.truth)


def test_heldout_uses_only_unseen_families_per_manifest() -> None:
    manifest = json.loads((DATASETS / "manifest.json").read_text())
    held = [e for e in manifest["bundles"].values() if e["split"] == "heldout"]
    assert len(held) == 30
    for entry in held:  # metadata only; held-out files are not opened
        assert set(entry["families"].values()) <= set(HELDOUT_FAMILIES)
    assert not set(DEV_FAMILIES) & set(HELDOUT_FAMILIES)
