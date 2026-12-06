"""Load and check small numerical artifacts produced by the offline fitting script."""
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..common import ROOT, digest
from .pipeline import FEATURES, Adapter, ReferenceDifference, RegionalLogistic

EVIDENCE = ROOT / "evidence" / "synthetic"
MODEL_VERSIONS = ("reference-v1", "regional-logistic-v1")


@dataclass(frozen=True)
class Model:
    version: str
    adapter: Adapter
    thresholds: tuple[float, float]
    artifact_hash: str


def numbers(values: list[float], size: int) -> np.ndarray:
    if len(values) != size or not all(type(v) in (int, float) and math.isfinite(v) for v in values):
        raise ValueError("Invalid numeric model artifact")
    return np.asarray(values, dtype=np.float64)


def load_models(dataset_hash: str, path: Path = EVIDENCE / "model-v1.json") -> tuple[dict[str, Model], dict]:
    with path.open("rb") as stream:
        raw = stream.read(131_073)
    if len(raw) > 131_072:
        raise ValueError("Oversized model artifact")
    spec = json.loads(raw)
    if spec["schemaVersion"] != 1 or spec["datasetSha256"] != dataset_hash or spec["features"] != list(FEATURES):
        raise ValueError("Model artifact does not match the dataset or features")
    if tuple(sorted(spec["models"])) != MODEL_VERSIONS or not re.fullmatch(r"[0-9a-f]{64}", dataset_hash):
        raise ValueError("Unknown model version")
    learned = spec["models"][MODEL_VERSIONS[1]]
    size = len(FEATURES)
    center, scale, weights = (numbers(learned[key], size) for key in ("mean", "scale", "weights"))
    if np.any(scale <= 0):
        raise ValueError("Invalid scale")
    bias = float(numbers([learned["bias"]], 1)[0])
    adapters: tuple[Adapter, Adapter] = (ReferenceDifference(), RegionalLogistic(center, scale, weights, bias))
    models = {}
    for version, adapter in zip(MODEL_VERSIONS, adapters, strict=True):
        low, high = numbers(spec["models"][version]["thresholds"], 2).tolist()
        if not 0 <= low <= high <= 1:
            raise ValueError("Invalid thresholds")
        models[version] = Model(version, adapter, (low, high), digest(raw))
    return models, spec
