"""Product categories that have fitted models on disk, and the detectors built from them.

`artifacts/<category>/manifest.json` records every model file with its SHA-256. Nothing is parsed before its hash
has been checked, and detectors are built lazily so a server starts quickly.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any

from .common import ROOT
from .detection import Detector
from .detection.backbone import OnnxBackbone
from .detection.detectors import FAMILIES, load_detector

ARTIFACTS = ROOT / "artifacts"
MAX_MANIFEST_BYTES = 256 * 1024
MAX_VALIDATION_BYTES = 2 * 1024 * 1024
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
HASH = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class ModelEntry:
    version: str
    family: str
    file: str
    sha256: str
    config: dict[str, Any]


@dataclass(frozen=True)
class CategoryRecord:
    id: str
    dataset: str
    dataset_category: str
    license: str
    data_manifest_sha256: str
    trained_images: int
    backbone_file: str
    backbone_sha256: str
    models: dict[str, ModelEntry]
    directory: Path


def read_category(directory: Path) -> CategoryRecord:
    path = directory / "manifest.json"
    if path.stat().st_size > MAX_MANIFEST_BYTES:
        raise ValueError("Category manifest is too large")
    raw = json.loads(path.read_bytes())
    if raw.get("schemaVersion") != 1 or not NAME.fullmatch(raw["category"]) or raw["category"] != directory.name:
        raise ValueError(f"Invalid category manifest in {directory.name}")
    models = {}
    for version, item in raw["models"].items():
        if not NAME.fullmatch(version) or item["family"] not in FAMILIES or not HASH.fullmatch(item["sha256"]):
            raise ValueError(f"Invalid model entry {version}")
        if "/" in item["file"] or "\\" in item["file"] or item["file"].startswith("."):
            raise ValueError(f"Model file name {item['file']!r} is not allowed")
        models[version] = ModelEntry(version, item["family"], item["file"], item["sha256"], item["config"])
    backbone = raw["backbone"]
    if not HASH.fullmatch(backbone["sha256"]) or "/" in backbone["file"] or "\\" in backbone["file"]:
        raise ValueError("Invalid backbone entry")
    return CategoryRecord(raw["category"], raw["dataset"], raw["datasetCategory"], raw["license"],
                          raw["dataManifestSha256"], int(raw["trainImages"]), backbone["file"], backbone["sha256"],
                          models, directory)


def is_non_commercial(license_text: str) -> bool:
    """True for licences such as CC BY-NC-SA that forbid commercial use."""
    return "NC" in license_text.upper().replace("-", " ").split()


class Artifacts:
    """Discovers categories under one folder and builds detectors on first use."""

    def __init__(self, root: Path = ARTIFACTS, threads: int = 0, allow_non_commercial: bool = True):
        self.root, self.threads, self.allow_non_commercial = root, threads, allow_non_commercial
        self._records: dict[str, CategoryRecord] = {}
        self._detectors: dict[tuple[str, str], Detector] = {}
        self._backbones: dict[str, OnnxBackbone] = {}
        self._validation: dict[str, dict[str, Any] | None] = {}
        self._lock = Lock()
        self.refresh()

    def refresh(self) -> None:
        records = {}
        if self.root.is_dir():
            for folder in sorted(self.root.iterdir()):
                if (folder / "manifest.json").is_file():
                    record = read_category(folder)
                    if self.allow_non_commercial or not is_non_commercial(record.license):
                        records[record.id] = record
        self._records = records
        self._validation = {}

    @property
    def categories(self) -> dict[str, CategoryRecord]:
        return self._records

    def detector(self, category: str, version: str) -> Detector:
        with self._lock:
            key = (category, version)
            if key not in self._detectors:
                record = self._records[category]
                entry = record.models[version]
                backbone = None
                if entry.family != "reference":
                    if record.backbone_sha256 not in self._backbones:
                        self._backbones[record.backbone_sha256] = OnnxBackbone(
                            self.root / record.backbone_file, record.backbone_sha256, self.threads)
                    backbone = self._backbones[record.backbone_sha256]
                self._detectors[key] = load_detector(record.directory / entry.file, entry.sha256, entry.family,
                                                     backbone)
            return self._detectors[key]

    def validation(self, category: str) -> dict[str, Any] | None:
        """The validation scores and default thresholds written by `tools.calibrate`, or None if they are
        missing or were calibrated on different data than the models were fitted on."""
        with self._lock:
            if category not in self._validation:
                self._validation[category] = self._read_validation(self._records[category])
            return self._validation[category]

    @staticmethod
    def _read_validation(record: CategoryRecord) -> dict[str, Any] | None:
        path = record.directory / "validation.json"
        if not path.is_file() or path.stat().st_size > MAX_VALIDATION_BYTES:
            return None
        body = json.loads(path.read_bytes())
        if body.get("schemaVersion") != 1 or body.get("dataManifestSha256") != record.data_manifest_sha256:
            return None
        return body

    def default_policy(self, category: str, version: str) -> dict[str, Any] | None:
        """Policy 1 of a model: the thresholds chosen on the validation split. None if the model is not calibrated."""
        body = self.validation(category)
        entry = body["models"].get(version) if body else None
        return entry["default"] if entry else None

    def usable(self, category: str) -> list[ModelEntry]:
        """The models of a category that can run: fitted and calibrated."""
        record = self._records[category]
        return [entry for entry in record.models.values() if self.default_policy(category, entry.version)]
