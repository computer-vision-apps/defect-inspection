"""Detectors that combine the shared backbone with a fitted PaDiM or PatchCore model, and their file formats."""
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2 as cv
import numpy as np

from . import Detector, Inference
from .artifacts import load_arrays
from .backbone import OnnxBackbone, preprocess
from .embedding import padim_embedding, patchcore_embedding
from .maps import display_base, fit_map, smooth
from .padim import Padim, padim_map
from .patchcore import PatchCore, patchcore_map
from .reference import Golden, ReferenceDetector

BATCH = 16
FAMILIES = ("padim", "patchcore", "reference")


@dataclass(frozen=True)
class FeatureConfig:
    input_size: int = 256
    grid: int = 32
    sigma: float = 4.0

    @classmethod
    def from_dict(cls, values: dict[str, Any]) -> "FeatureConfig":
        return cls(int(values["input_size"]), int(values["grid"]), float(values["sigma"]))


class FeatureDetector:
    """Scores photos with `backbone` features and a fitted per-patch model."""

    def __init__(self, family: str, backbone: OnnxBackbone, model: Padim | PatchCore, config: FeatureConfig):
        if family not in ("padim", "patchcore"):
            raise ValueError(f"Unknown feature model family {family}")
        self.family, self.backbone, self.model, self.config = family, backbone, model, config

    def embeddings(self, images: list[np.ndarray]) -> np.ndarray:
        """Patch vectors of shape (N, P, D) for a list of photos."""
        batch = np.stack([preprocess(image, self.config.input_size) for image in images])
        features = self.backbone.features(batch)
        build = padim_embedding if self.family == "padim" else patchcore_embedding
        return build(features, self.config.grid)

    def raw_maps(self, images: list[np.ndarray]) -> list[np.ndarray]:
        """One smoothed anomaly map per photo at `input_size` x `input_size`."""
        maps: list[np.ndarray] = []
        for start in range(0, len(images), BATCH):
            for embedding in self.embeddings(images[start:start + BATCH]):
                if isinstance(self.model, Padim):
                    grid_map = padim_map(self.model, embedding)
                else:
                    grid_map = patchcore_map(self.model, embedding)
                maps.append(smooth(grid_map, self.config.input_size, self.config.sigma))
        return maps

    def infer(self, image: np.ndarray) -> Inference:
        raw = self.raw_maps([image])[0]
        base = display_base(image)
        return Inference(float(raw.max()), fit_map(raw, base), base)


def padim_to_arrays(model: Padim) -> dict[str, np.ndarray]:
    return {"channels": model.channels, "mean": model.mean, "precision": model.precision}


def patchcore_to_arrays(model: PatchCore) -> dict[str, np.ndarray]:
    return {"bank": model.bank}


def golden_to_arrays(golden: Golden) -> dict[str, np.ndarray]:
    ok, encoded = cv.imencode(".png", golden.image)
    if not ok:
        raise ValueError("Could not encode the golden image")
    return {"image_png": encoded.reshape(-1), "points": golden.points, "descriptors": golden.descriptors}


def load_detector(path: Path, sha256: str, family: str, backbone: OnnxBackbone | None) -> Detector:
    """Load one fitted model file. Raises ValueError if the file does not match its recorded hash."""
    arrays, config = load_arrays(path, sha256)
    if family == "reference":
        image = cv.imdecode(arrays["image_png"], cv.IMREAD_COLOR)
        if image is None:
            raise ValueError("The golden image in the artifact cannot be decoded")
        return ReferenceDetector(Golden(image, arrays["points"], arrays["descriptors"]))
    if backbone is None:
        raise ValueError("A feature model needs the backbone file")
    settings = FeatureConfig.from_dict(config)
    if family == "padim":
        model: Padim | PatchCore = Padim(arrays["channels"], arrays["mean"], arrays["precision"], settings.grid)
    elif family == "patchcore":
        model = PatchCore(arrays["bank"], settings.grid)
    else:
        raise ValueError(f"Unknown model family {family}")
    return FeatureDetector(family, backbone, model, settings)
