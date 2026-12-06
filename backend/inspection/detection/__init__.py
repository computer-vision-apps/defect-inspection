"""Anomaly detectors for real products: what they return and how the app talks to them.

A detector looks at one photo and returns an `Inference`: one score for the whole image and, usually, a map
that says where the image looks unusual. Turning a score into "looks fine", "needs review" or "likely defect"
is done outside the detector, with the thresholds of a saved policy (see `vision.classify`).
"""
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np

from ..common import Box

# Failure codes a detector may report instead of a score.
ALIGNMENT_FAILED = "alignment_failed"


@dataclass(frozen=True)
class Alignment:
    """How well a photo was matched to the golden image of a reference-difference model."""
    status: str  # "ok" or "failed"
    matches: int
    inliers: int
    inlier_ratio: float


@dataclass(frozen=True)
class PixelProjection:
    """How to map a source annotation to the valid pixels of an aligned heat map."""

    source_size: tuple[int, int]  # (width, height) before applying the homography
    homography: np.ndarray
    valid: np.ndarray


@dataclass(frozen=True)
class Inference:
    score: float | None
    # Anomaly map in the coordinates of `base`, same height and width as `base`. None when no score exists.
    anomaly_map: np.ndarray | None
    # The image the map belongs on: the aligned photo for the reference model, the resized photo otherwise.
    base: np.ndarray
    reason: str | None = None
    alignment: Alignment | None = None
    regions: list[dict] = field(default_factory=list)
    # Set by detectors that draw their own picture or choose their own region (the synthetic tray).
    overlay: np.ndarray | None = None
    box: Box | None = None
    top_region: str | None = None
    details: dict[str, Any] = field(default_factory=dict)
    projection: PixelProjection | None = None


class Detector(Protocol):
    family: str

    def infer(self, image: np.ndarray) -> Inference:
        """Score one BGR uint8 photo."""
        ...
