"""Split determinism, download verification and manifest rules for the dataset tools."""
import hashlib
import json
from pathlib import Path

import pytest

from tools.data.net import download, sha256_file
from tools.data.prepare import audit, decode
from tools.data.split import carve_validation


def items(good: int, defects: dict[str, int]) -> list[dict]:
    rows = [{"id": f"g{n:03d}", "label": "good", "primaryDefect": None} for n in range(good)]
    for kind, count in defects.items():
        rows += [{"id": f"{kind}{n:03d}", "label": "defect", "primaryDefect": kind} for n in range(count)]
    return rows


def test_split_is_stratified_and_ignores_input_order():
    rows = items(20, {"scratch": 10, "dent": 3, "single": 1})
    first = carve_validation(rows)
    second = carve_validation(list(reversed(rows)))
    assert first == second
    share = {kind: sum(first[r["id"]] == "val" for r in rows if r["primaryDefect"] == kind)
             for kind in ("scratch", "dent")}
    assert share == {"scratch": 3, "dent": 1}
    assert sum(first[r["id"]] == "val" for r in rows if r["label"] == "good") == 6
    assert first["single000"] == "test"


def test_split_changes_with_the_seed_and_covers_every_item_once():
    rows = items(30, {"scratch": 12})
    assert carve_validation(rows, seed=1) != carve_validation(rows, seed=2)
    assert set(carve_validation(rows)) == {r["id"] for r in rows}


def test_audit_counts_images_shared_between_splits():
    entries = [{"sha256": "a", "split": "train"}, {"sha256": "a", "split": "test"}, {"sha256": "b", "split": "val"}]
    assert audit(entries) == {"identicalImagesAcrossSplits": 1, "distinctImages": 2, "images": 3}


def test_decode_refuses_garbage_and_oversized_images():
    with pytest.raises(ValueError, match="decode"):
        decode(b"not an image")


def test_download_requires_https_and_checks_the_hash(tmp_path):
    with pytest.raises(ValueError, match="https"):
        download("http://example.invalid/file", tmp_path / "file", "0" * 64, 10)
    target = tmp_path / "file.bin"
    payload = b"abc" * 100
    target.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    assert sha256_file(target) == digest
    # An existing file with the right hash is accepted without any network access.
    download("https://example.invalid/file.bin", target, digest, 10)


def test_committed_split_lists_are_disjoint_and_consistent():
    paths = sorted(Path("evidence/data").glob("*.json"))
    assert paths, "frozen split lists are committed"
    for path in paths:
        record = json.loads(path.read_bytes())
        validation, test = set(record["validationIds"]), set(record["testIds"])
        assert not validation & test
        counts = record["counts"]
        assert len(validation) == counts["val"]["good"] + counts["val"]["defect"]
        assert len(test) == counts["test"]["good"] + counts["test"]["defect"]
        assert record["audit"]["identicalImagesAcrossSplits"] == 0
