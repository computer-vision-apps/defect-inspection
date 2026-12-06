"""Read a prepared dataset category: a hashed manifest, the images and the ground-truth masks.

Files are read with a byte bound and compared with the SHA-256 in the manifest before they are decoded.
"""
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2 as cv
import numpy as np

from .common import digest

MAX_MANIFEST_BYTES = 8 * 1024 * 1024
MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_PIXELS = 16_000_000
SPLITS = ("train", "val", "test")


@dataclass(frozen=True)
class Sample:
    id: str
    split: str
    label: str  # "good" or "defect"
    defect_types: tuple[str, ...]
    primary_defect: str | None
    image: str
    mask: str | None
    sha256: str
    width: int
    height: int

    @property
    def is_defect(self) -> bool:
        return self.label == "defect"


class PreparedSet:
    def __init__(self, directory: Path):
        self.directory = directory
        path = directory / "manifest.json"
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            raise ValueError("Dataset manifest is too large")
        raw = path.read_bytes()
        self.manifest_sha256 = digest(raw)
        manifest = json.loads(raw)
        if manifest.get("schemaVersion") != 1:
            raise ValueError("Unsupported dataset manifest version")
        self.dataset: str = manifest["dataset"]
        self.category: str = manifest["category"]
        self.license: str = manifest["license"]
        self.samples = {item["id"]: _sample(item) for item in manifest["items"]}

    def split(self, name: str) -> list[Sample]:
        if name not in SPLITS:
            raise ValueError(f"Unknown split {name}")
        return [s for s in self.samples.values() if s.split == name]

    def _read(self, relative: str, expected: str | None) -> bytes:
        path = (self.directory / relative).resolve()
        if self.directory.resolve() not in path.parents:
            raise ValueError("Dataset file escapes its folder")
        if path.stat().st_size > MAX_IMAGE_BYTES:
            raise ValueError("Dataset file is larger than the allowed size")
        raw = path.read_bytes()
        if expected is not None and digest(raw) != expected:
            raise ValueError(f"{relative} does not match the manifest SHA-256")
        return raw

    def read_bytes(self, sample: Sample) -> bytes:
        return self._read(sample.image, sample.sha256)

    def read_image(self, sample: Sample) -> np.ndarray:
        image = cv.imdecode(np.frombuffer(self.read_bytes(sample), np.uint8), cv.IMREAD_COLOR)
        if image is None or image.shape[0] * image.shape[1] > MAX_PIXELS:
            raise ValueError(f"{sample.id} cannot be decoded within the pixel bound")
        return image

    def read_mask(self, sample: Sample) -> np.ndarray | None:
        """Ground truth as uint8 with 1 where any defect is marked, or None for a good part."""
        if sample.mask is None:
            return None
        raw = self._read(sample.mask, None)
        layer = cv.imdecode(np.frombuffer(raw, np.uint8), cv.IMREAD_UNCHANGED)
        if layer is None or layer.shape[:2] != (sample.height, sample.width):
            raise ValueError(f"The mask of {sample.id} does not match its image")
        return (layer > 0).astype(np.uint8)


def _sample(item: dict[str, Any]) -> Sample:
    return Sample(item["id"], item["split"], item["label"], tuple(item["defectTypes"]), item["primaryDefect"],
                  item["image"], item["mask"], item["sha256"], int(item["width"]), int(item["height"]))
