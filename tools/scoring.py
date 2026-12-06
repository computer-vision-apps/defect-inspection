"""Run a detector over prepared samples and keep what the evaluation needs: score, timing and a standard map."""
from dataclasses import dataclass
from time import perf_counter

import cv2 as cv
import numpy as np

from backend.inspection.detection import Alignment, Detector, Inference
from backend.inspection.prepared import PreparedSet, Sample

STANDARD = 256  # maps and masks are compared at this size for pixel metrics, for every model
WARMUP = 3


@dataclass
class Scored:
    sample: Sample
    score: float | None
    reason: str | None
    alignment: Alignment | None
    latency_ms: float
    standard_map: np.ndarray | None  # standardized map, reduced to valid pixels after alignment
    standard_mask: np.ndarray | None  # matching ground truth, only when requested


def score_samples(detector: Detector, data: PreparedSet, samples: list[Sample],
                  keep_maps: bool = False) -> list[Scored]:
    """Score each sample alone (batch size one), so latencies are what a request would see."""
    if samples:
        for _ in range(WARMUP):
            detector.infer(data.read_image(samples[0]))
    results = []
    for sample in samples:
        image = data.read_image(sample)
        started = perf_counter()
        inference = detector.infer(image)
        latency = (perf_counter() - started) * 1000
        small, mask = standard_pair(data, sample, inference) if keep_maps else (None, None)
        results.append(Scored(sample, inference.score, inference.reason, inference.alignment, latency, small, mask))
    return results


def standard_pair(data: PreparedSet, sample: Sample, inference: Inference
                  ) -> tuple[np.ndarray | None, np.ndarray | None]:
    heat_map, projection = inference.anomaly_map, inference.projection
    if heat_map is None:
        return None, None
    truth = data.read_mask(sample)
    if truth is None and sample.is_defect:
        return None, None  # Missing annotation cannot count as known background.
    size = (STANDARD, STANDARD)
    heat = cv.resize(heat_map, size, interpolation=cv.INTER_LINEAR)
    if truth is not None and projection is not None:
        working_mask = cv.resize(truth, projection.source_size, interpolation=cv.INTER_NEAREST)
        truth = cv.warpPerspective(working_mask, projection.homography, (heat_map.shape[1], heat_map.shape[0]),
                                   flags=cv.INTER_NEAREST)
    mask = (np.zeros(size, bool) if truth is None else
            cv.resize(truth, size, interpolation=cv.INTER_NEAREST) > 0)
    if projection is not None:
        valid = cv.resize(projection.valid.astype(np.uint8), size, interpolation=cv.INTER_NEAREST) > 0
        mask = mask[valid]
        if sample.is_defect and not mask.any():
            return None, None  # The defect falls outside the overlap used by the reference detector.
        heat = heat[valid]
    return heat, mask
