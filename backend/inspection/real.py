"""Inspect one photo of a real product category: load it, score it, and turn the score into a finding.

A photo is either an upload (`u-<32 hex>`, private to the browser that sent it) or a sample from the category's
test split (`s-<sample id>`). The detector, thresholds and model come from the job, so a finding can always be traced
to the exact model file and policy that produced it.
"""
import json
import re
from pathlib import Path
from time import perf_counter

import numpy as np

from .categories import Artifacts, CategoryRecord, is_non_commercial
from .common import png
from .detection import Inference
from .detection.maps import overlay, top_box
from .prepared import PreparedSet
from .store import Denied
from .uploads import UPLOAD_ID, UploadStore, decode
from .vision import classify

SAMPLE_ID = re.compile(r"s-[A-Za-z0-9_.-]{1,64}")
ASSET_ID = re.compile(rf"{UPLOAD_ID.pattern}|{SAMPLE_ID.pattern}")


class Samples:
    """Test-split photos of the datasets, read from the prepared folders and checked against their manifests."""

    def __init__(self, data_root: Path, library: Artifacts, allow_non_commercial: bool = True):
        self.data_root, self.library, self.allow_non_commercial = data_root, library, allow_non_commercial
        self._sets: dict[str, PreparedSet | None] = {}

    def _open(self, record: CategoryRecord) -> PreparedSet | None:
        if not self.allow_non_commercial and is_non_commercial(record.license):
            return None
        if record.id not in self._sets:
            folder = self.data_root / "prepared" / record.dataset / record.dataset_category
            opened = PreparedSet(folder) if (folder / "manifest.json").is_file() else None
            if opened is not None and opened.manifest_sha256 != record.data_manifest_sha256:
                opened = None
            self._sets[record.id] = opened
        return self._sets[record.id]

    def listing(self, record: CategoryRecord) -> list[dict]:
        data = self._open(record)
        if data is None:
            return []
        return [{"id": "s-" + s.id, "label": s.label, "defectType": s.primary_defect}
                for s in sorted(data.split("test"), key=lambda item: item.id)]

    def has(self, record: CategoryRecord, asset: str) -> bool:
        data = self._open(record)
        return data is not None and asset[2:] in data.samples and data.samples[asset[2:]].split == "test"

    def image(self, record: CategoryRecord, asset: str) -> np.ndarray:
        data = self._open(record)
        if data is None or not self.has(record, asset):
            raise Denied(404, "sample_not_found")
        return data.read_image(data.samples[asset[2:]])

    def photo(self, record: CategoryRecord, asset: str) -> bytes:
        data = self._open(record)
        if data is None or not self.has(record, asset):
            raise Denied(404, "sample_not_found")
        return data.read_bytes(data.samples[asset[2:]])


class RealInspector:
    def __init__(self, library: Artifacts, uploads: UploadStore, samples: Samples):
        self.library, self.uploads, self.samples = library, uploads, samples

    def load(self, owner: str, record: CategoryRecord, asset: str) -> np.ndarray:
        if asset.startswith("u-"):
            return decode(self.uploads.content(owner, asset)[1])
        return self.samples.image(record, asset)

    def inspect(self, job: dict, asset: str) -> tuple[str, dict, bytes, bytes]:
        """Score one photo of a job. Returns what `Store.record` saves: id, finding, aligned PNG, overlay PNG."""
        rule = json.loads(job["policy"])
        record = self.library.categories[job["category"]]
        image = self.load(job["owner"], record, asset)
        detector = self.library.detector(record.id, job["model"])
        started = perf_counter()
        result = detector.infer(image)
        box = None if result.anomaly_map is None else top_box(result.anomaly_map)
        finding = describe(result, rule["low"], rule["high"], box)
        finding["policyVersion"] = rule["version"]
        picture = overlay(result.base, result.anomaly_map, rule["low"], rule["high"], box)
        finding["latencyMs"] = (perf_counter() - started) * 1000
        return asset, finding, png(result.base), png(picture)


def describe(result: Inference, low: float, high: float, box: tuple[int, int, int, int] | None) -> dict:
    alignment = result.alignment
    height, width = result.base.shape[:2]
    return {
        "candidate": classify(result.score, low, high), "score": result.score, "low": low, "high": high,
        "reason": result.reason, "topRegion": None, "regions": [], "pixelGate": None,
        "box": None if box is None else list(box), "size": [width, height],
        "alignment": None if alignment is None else {
            "status": alignment.status, "matches": alignment.matches, "inliers": alignment.inliers,
            "inlierRatio": round(alignment.inlier_ratio, 4)},
    }

