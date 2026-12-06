"""Anchor-based alignment, regional evidence and score adapters for the synthetic tray.

Everything here assumes the tray geometry in `TrayGeometry`; real products use `detection/` instead.
"""
from dataclasses import dataclass
from typing import Protocol

import cv2 as cv
import numpy as np

from ..common import Box, rect
from ..detection import Inference
from ..vision import classify
from .tray import TRAY, TrayGeometry, reference

PIXEL_GATE = 21.0
TEMPLATE = reference()
GRAY_REF = cv.cvtColor(TEMPLATE, cv.COLOR_BGR2GRAY).astype(np.float32)
FEATURES = ("mean_abs", "changed_fraction", "dark_fraction", "bright_fraction",
            "mean_signed", "p90_abs", "horizontal_edges", "vertical_edges", "largest_fraction")


@dataclass(frozen=True)
class Region:
    name: str
    roi: Box
    box: Box
    features: tuple[float, ...]
    delta: np.ndarray


@dataclass
class Observation:
    aligned: np.ndarray
    regions: list[Region]
    reason: str | None


class Adapter(Protocol):
    def score(self, region: Region) -> float: ...


def find_anchors(image: np.ndarray, geometry: TrayGeometry = TRAY) -> np.ndarray | None:
    points = []
    for x, y in geometry.anchors.astype(int):
        r = 19
        patch = image[y-r:y+r+1, x-r:x+r+1].astype(np.int16)
        blue, green, red = patch.transpose(2, 0, 1)
        rows, cols = np.nonzero((red - green > 64) & (green - blue > 55))
        if not 18 <= len(rows) <= 90:
            return None
        points.append((x-r+cols.mean(), y-r+rows.mean()))
    return np.array(points, dtype=np.float32)


def measure(name: str, delta: np.ndarray, geometry: TrayGeometry = TRAY) -> Region:
    x, y, w, h = geometry.regions[name]
    local = delta[y:y+h, x:x+w]
    absolute = np.abs(local)
    active = absolute >= PIXEL_GATE
    count, _, stats, _ = cv.connectedComponentsWithStats(active.astype(np.uint8), connectivity=8)
    box = (x, y, w, h)
    fraction = 0.0
    if count > 1:
        a, b, bw, bh, area = map(int, stats[1 + stats[1:, cv.CC_STAT_AREA].argmax()])
        box, fraction = (x + a, y + b, bw, bh), area / (w * h)
    features = (
        float(absolute.mean() / 255), float(active.mean()), float((local <= -PIXEL_GATE).mean()),
        float((local >= PIXEL_GATE).mean()), float(local.mean() / 255),
        float(np.quantile(absolute, .9) / 255),
        float(np.abs(np.diff(local, axis=1)).mean() / 255),
        float(np.abs(np.diff(local, axis=0)).mean() / 255), fraction,
    )
    return Region(name, (x, y, w, h), box, features, absolute)


def observe(image: np.ndarray, geometry: TrayGeometry = TRAY) -> Observation:
    points = find_anchors(image, geometry)
    if points is None:
        return Observation(image, [], "alignment_unavailable")
    matrix = cv.getAffineTransform(points[:3], geometry.anchors[:3])
    error = np.linalg.norm(matrix @ np.append(points[3], 1) - geometry.anchors[3])
    if abs(np.linalg.det(np.asarray(matrix[:, :2], dtype=np.float64)) - 1) > .18 or error > 2.0:
        return Observation(image, [], "alignment_unavailable")
    aligned = cv.warpAffine(image, matrix, geometry.size)
    gray = cv.cvtColor(aligned, cv.COLOR_BGR2GRAY).astype(np.float32)
    # Unmarked carrier patch estimates global exposure before the regional residual.
    patch = (geometry.exposure_rows, geometry.exposure_cols)
    offset = float(np.median(gray[patch] - GRAY_REF[patch]))
    local = gray - GRAY_REF - offset
    return Observation(aligned, [measure(name, local, geometry) for name in geometry.regions], None)


class ReferenceDifference:
    def score(self, region: Region) -> float:
        return region.features[1]


def sigmoid(values: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(values, -60, 60)))


@dataclass(frozen=True)
class RegionalLogistic:
    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray
    bias: float

    def score(self, region: Region) -> float:
        return float(sigmoid((np.asarray(region.features) - self.mean) / self.scale @ self.weights + self.bias))


def predict(observation: Observation, adapter: Adapter, thresholds: tuple[float, float]) -> dict:
    low, high = thresholds
    candidates = [(adapter.score(region), region) for region in observation.regions]
    score, top = max(candidates, key=lambda pair: pair[0]) if candidates else (None, None)
    return {
        "candidate": classify(score, low, high), "score": score, "low": low, "high": high,
        "reason": observation.reason, "pixelGate": PIXEL_GATE, "topRegion": top.name if top else None,
        "regions": [{"name": region.name, "roi": region.roi, "box": region.box, "score": value,
                     "changedFraction": region.features[1], "hasComponent": region.features[8] > 0}
                    for value, region in candidates],
    }


def heatmap(observation: Observation, finding: dict, geometry: TrayGeometry = TRAY) -> np.ndarray:
    if not observation.regions:
        return observation.aligned.copy()
    width, height = geometry.size
    values = np.zeros((height, width), np.uint8)
    for region in observation.regions:
        x, y, w, h = region.roi
        values[y:y+h, x:x+w] = np.uint8(region.delta.clip(0, 100) * 2.55)
    colors = cv.applyColorMap(values, cv.COLORMAP_INFERNO)
    overlay = np.where((values > 0)[..., None],
                       cv.addWeighted(observation.aligned, .45, colors, .55, 0), observation.aligned)
    top = next(region for region in observation.regions if region.name == finding["topRegion"])
    rect(overlay, top.roi, (20, 20, 20), 3)
    rect(overlay, top.roi, (255, 255, 255), 1)
    rect(overlay, top.box, (255, 246, 141), 1)
    return overlay


class TrayDetector:
    """The anchor-based tray pipeline behind the common detector interface, one adapter per model."""
    family = "tray"

    def __init__(self, adapter: Adapter, geometry: TrayGeometry = TRAY):
        self.adapter, self.geometry = adapter, geometry

    def infer(self, image: np.ndarray) -> Inference:
        observation = observe(image, self.geometry)
        scored = [(self.adapter.score(region), region) for region in observation.regions]
        if not scored:
            return Inference(None, None, observation.aligned, observation.reason)
        score, top = max(scored, key=lambda pair: pair[0])
        regions = [{"name": r.name, "roi": r.roi, "box": r.box, "score": value, "changedFraction": r.features[1],
                    "hasComponent": r.features[8] > 0} for value, r in scored]
        overlay = heatmap(observation, {"topRegion": top.name}, self.geometry)
        width, height = self.geometry.size
        deltas = np.zeros((height, width), np.float32)
        for region in observation.regions:
            x, y, w, h = region.roi
            deltas[y:y+h, x:x+w] = region.delta / 255.0
        return Inference(score, deltas, observation.aligned, None, None, regions, overlay, top.box, top.name,
                         {"pixelGate": PIXEL_GATE, "hasComponent": top.features[8] > 0})
