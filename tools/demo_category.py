"""A tiny demo category for tests and browser checks: one textured board, fitted without any download.

    python -m tools.demo_category OUT_DIR

writes `OUT_DIR/artifacts`, `OUT_DIR/data` and two photos in `OUT_DIR/photos` (a good board and one with a
black patch). The reference model is fitted on the board itself, and the validation scores are made up to give the
threshold explorer something to show.
"""
import sys
from pathlib import Path
from typing import Any

import cv2 as cv
import numpy as np

from backend.inspection import policy
from backend.inspection.common import digest, json_bytes
from backend.inspection.detection.artifacts import save_arrays
from backend.inspection.detection.detectors import golden_to_arrays
from backend.inspection.detection.reference import make_golden

CATEGORY, MODEL = "demo-board", "reference-orb-v1"
ALTERNATE = "reference-orb-v2"
GOOD_SCORES = [0.02, 0.03, 0.05, 0.04]
BAD_SCORES = [0.40, 0.50, 0.60]
LOW, HIGH = 0.10, 0.30


def board(seed: int = 11) -> np.ndarray:
    rng = np.random.default_rng(seed)
    image = np.full((480, 640, 3), 120, np.uint8)
    for _ in range(160):
        x, y = int(rng.integers(0, 640)), int(rng.integers(0, 480))
        color = tuple(int(v) for v in rng.integers(20, 235, 3))
        cv.circle(image, (x, y), int(rng.integers(3, 14)), color, -1)
    return image


def moved(image: np.ndarray) -> np.ndarray:
    matrix = np.asarray(cv.getRotationMatrix2D((320, 240), 3, 1.0), dtype=np.float64)
    matrix[:, 2] += (8, -6)
    return cv.warpAffine(image, matrix, (640, 480), borderMode=cv.BORDER_REFLECT)


def scratched(image: np.ndarray) -> np.ndarray:
    damaged = image.copy()
    cv.rectangle(damaged, (300, 200), (380, 250), (0, 0, 0), -1)
    return damaged


def encoded(image: np.ndarray, extension: str = ".png") -> bytes:
    ok, data = cv.imencode(extension, image)
    assert ok
    return bytes(data)


def build_dataset(data_root: Path, license_text: str = "CC BY 4.0", *, part: str = "board") -> str:
    """A prepared dataset with one good and one damaged test photo and one training photo. Returns its hash."""
    folder = data_root / "prepared" / "visa" / part
    (folder / "images").mkdir(parents=True, exist_ok=True)
    items = []
    for name, split, label, image in (("t0", "test", "good", moved(board())),
                                      ("t1", "test", "defect", scratched(moved(board()))),
                                      ("n0", "train", "good", board())):
        raw = encoded(image)
        (folder / "images" / f"{name}.png").write_bytes(raw)
        items.append({"id": name, "split": split, "label": label, "defectTypes": [] if label == "good" else ["hole"],
                      "primaryDefect": None if label == "good" else "hole", "image": f"images/{name}.png",
                      "mask": None, "sha256": digest(raw), "width": 640, "height": 480})
    manifest = json_bytes({"schemaVersion": 1, "dataset": "visa", "category": part, "license": license_text,
                           "items": items})
    (folder / "manifest.json").write_bytes(manifest)
    return digest(manifest)


def build_artifacts(root: Path, data_hash: str, license_text: str = "CC BY 4.0", *,
                    category: str = CATEGORY, part: str = "board", alternate: bool = False) -> Path:
    folder = root / category
    model_hash = save_arrays(folder / "ref.npz", golden_to_arrays(make_golden(board())), {})
    zero = "0" * 64
    manifest: dict[str, Any] = {
        "schemaVersion": 1, "category": category, "dataset": "visa", "datasetCategory": part,
        "license": license_text, "dataManifestSha256": data_hash, "trainImages": 1,
        "backbone": {"file": "none.onnx", "sha256": zero},
        "models": {MODEL: {"family": "reference", "file": "ref.npz", "sha256": model_hash, "config": {}}},
    }
    scores = {f"good-{i}": s for i, s in enumerate(GOOD_SCORES)} | {f"bad-{i}": s for i, s in enumerate(BAD_SCORES)}
    images = {name: {"label": "good" if name.startswith("good") else "defect",
                     "defectType": None if name.startswith("good") else "hole"} for name in scores}
    flags = [images[name]["label"] == "defect" for name in scores]
    counts = policy.count(list(scores.values()), flags, LOW, HIGH).as_dict()
    validation: dict[str, Any] = {
        "schemaVersion": 1, "category": category, "split": "val", "dataManifestSha256": data_hash,
        "images": images, "models": {MODEL: {"scores": scores, "default": {
            "low": LOW, "high": HIGH, "costs": [6, 3, 1], "counts": counts}}}}
    if alternate:
        # A second version of the same fitted reference isolates threshold changes during a model switch.
        low, high = 0.0005, 0.0006
        strict = policy.count(list(scores.values()), flags, low, high).as_dict()
        manifest["models"][ALTERNATE] = manifest["models"][MODEL]
        validation["models"][ALTERNATE] = {"scores": scores, "default": {
            "low": low, "high": high, "costs": [6, 3, 1], "counts": strict}}
    (folder / "manifest.json").write_bytes(json_bytes(manifest))
    (folder / "validation.json").write_bytes(json_bytes(validation))
    return root


def write_all(out: Path, *, alternates: bool = False) -> None:
    data_hash = build_dataset(out / "data")
    build_artifacts(out / "artifacts", data_hash, alternate=alternates)
    if alternates:
        secondary = build_dataset(out / "data", part="board-secondary")
        build_artifacts(out / "artifacts", secondary, category="demo-board-secondary", part="board-secondary")
    (out / "photos").mkdir(parents=True, exist_ok=True)
    (out / "photos" / "good-board.png").write_bytes(encoded(moved(board())))
    (out / "photos" / "damaged-board.png").write_bytes(encoded(scratched(moved(board()))))


if __name__ == "__main__":
    write_all(Path(sys.argv[1]), alternates="--alternates" in sys.argv[2:])
