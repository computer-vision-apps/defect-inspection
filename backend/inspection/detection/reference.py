"""Reference difference with feature-based alignment.

The photo is matched to a "golden" image of a good part with ORB keypoints, a ratio test and a RANSAC homography.
If too few matches survive, the model reports "alignment failed" instead of guessing. After warping, the model
removes global brightness differences with robust statistics (median and MAD) and takes a tolerant difference,
so a one-pixel misalignment of an edge does not count as a defect.
"""
from dataclasses import dataclass

import cv2 as cv
import numpy as np

from . import ALIGNMENT_FAILED, Alignment, Inference, PixelProjection

LONG_SIDE = 640
MIN_MATCHES = 15
MIN_INLIERS = 15
MIN_INLIER_RATIO = 0.25
RATIO = 0.75
RANSAC_PIXELS = 5.0
TOLERANCE = 5
MAD_SCALE = 1.4826


@dataclass(frozen=True)
class Golden:
    image: np.ndarray  # BGR at working resolution
    points: np.ndarray  # (K, 2) float32 keypoint coordinates
    descriptors: np.ndarray  # (K, 32) uint8 ORB descriptors


def working(image: np.ndarray) -> np.ndarray:
    scale = LONG_SIDE / max(image.shape[:2])
    if scale >= 1:
        return image
    height, width = (round(v * scale) for v in image.shape[:2])
    return cv.resize(image, (width, height), interpolation=cv.INTER_AREA)


def orb_features(image: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    gray = cv.cvtColor(image, cv.COLOR_BGR2GRAY)
    detector = cv.ORB.create(nfeatures=2000, fastThreshold=10)
    # The OpenCV stubs omit that the mask may be None.
    keypoints, descriptors = detector.detectAndCompute(gray, None)  # type: ignore[call-overload]
    if descriptors is None:
        return np.zeros((0, 2), np.float32), np.zeros((0, 32), np.uint8)
    return np.array([k.pt for k in keypoints], dtype=np.float32), descriptors


def make_golden(image: np.ndarray) -> Golden:
    picture = working(image)
    points, descriptors = orb_features(picture)
    return Golden(picture, points, descriptors)


def estimate_homography(photo: np.ndarray, golden: Golden) -> tuple[np.ndarray | None, Alignment]:
    """Homography from photo to golden coordinates, or None with the evidence for the failure."""
    points, descriptors = orb_features(photo)
    if len(descriptors) < 2 or len(golden.descriptors) < 2:
        return None, Alignment("failed", 0, 0, 0.0)
    pairs = cv.BFMatcher(cv.NORM_HAMMING).knnMatch(descriptors, golden.descriptors, k=2)
    good = [p[0] for p in pairs if len(p) == 2 and p[0].distance < RATIO * p[1].distance]
    if len(good) < MIN_MATCHES:
        return None, Alignment("failed", len(good), 0, 0.0)
    source = points[[m.queryIdx for m in good]].reshape(-1, 1, 2)
    target = golden.points[[m.trainIdx for m in good]].reshape(-1, 1, 2)
    matrix, inliers = cv.findHomography(source, target, cv.RANSAC, RANSAC_PIXELS, maxIters=3000, confidence=0.995)
    count = int(inliers.sum()) if inliers is not None else 0
    ratio = count / len(good)
    if matrix is None or count < MIN_INLIERS or ratio < MIN_INLIER_RATIO or not plausible(matrix, photo, golden):
        return None, Alignment("failed", len(good), count, ratio)
    return matrix, Alignment("ok", len(good), count, ratio)


def plausible(matrix: np.ndarray, photo: np.ndarray, golden: Golden) -> bool:
    """Reject warps that fold, flip or shrink the photo to a sliver."""
    height, width = photo.shape[:2]
    corners = np.array([[0, 0], [width, 0], [width, height], [0, height]], dtype=np.float32).reshape(-1, 1, 2)
    moved = cv.perspectiveTransform(corners, matrix).reshape(-1, 2)
    area = 0.5 * abs(np.dot(moved[:, 0], np.roll(moved[:, 1], -1)) - np.dot(moved[:, 1], np.roll(moved[:, 0], -1)))
    target = golden.image.shape[0] * golden.image.shape[1]
    edge_a, edge_b = moved[1] - moved[0], moved[2] - moved[1]
    cross = edge_a[0] * edge_b[1] - edge_a[1] * edge_b[0]
    return bool(0.4 < area / target < 2.5 and cross > 0)


def robust_gain(photo: np.ndarray, golden: np.ndarray, valid: np.ndarray) -> tuple[float, float]:
    """Brightness gain and offset that map the golden image onto the photo, from medians and MADs."""
    p, g = photo[valid], golden[valid]
    mad_g = MAD_SCALE * float(np.median(np.abs(g - np.median(g))))
    mad_p = MAD_SCALE * float(np.median(np.abs(p - np.median(p))))
    gain = float(np.clip(mad_p / mad_g, 0.6, 1.6)) if mad_g > 1.0 else 1.0
    return gain, float(np.median(p) - gain * np.median(g))


def residual(photo_gray: np.ndarray, golden_gray: np.ndarray, valid: np.ndarray) -> np.ndarray:
    gain, offset = robust_gain(photo_gray, golden_gray, valid)
    expected = gain * golden_gray + offset
    kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (TOLERANCE, TOLERANCE))
    upper, lower = cv.dilate(expected, kernel), cv.erode(expected, kernel)
    difference = np.maximum(photo_gray - upper, lower - photo_gray)
    return np.maximum(difference, 0) / 255.0


class ReferenceDetector:
    family = "reference"

    def __init__(self, golden: Golden):
        self.golden = golden
        self.gray = cv.cvtColor(golden.image, cv.COLOR_BGR2GRAY).astype(np.float32)

    def infer(self, image: np.ndarray) -> Inference:
        photo = working(image)
        matrix, alignment = estimate_homography(photo, self.golden)
        if matrix is None:
            return Inference(None, None, photo, ALIGNMENT_FAILED, alignment)
        height, width = self.gray.shape
        aligned = cv.warpPerspective(photo, matrix, (width, height))
        inside = cv.warpPerspective(np.full(photo.shape[:2], 255, np.uint8), matrix, (width, height))
        valid = cv.erode(inside, np.ones((15, 15), np.uint8)) > 0
        if valid.sum() < 0.25 * valid.size:
            return Inference(None, None, photo, ALIGNMENT_FAILED, alignment)
        gray = cv.cvtColor(aligned, cv.COLOR_BGR2GRAY).astype(np.float32)
        difference = cv.GaussianBlur(residual(gray, self.gray, valid), (0, 0), 3.0) * valid
        projection = PixelProjection((photo.shape[1], photo.shape[0]), matrix, valid)
        return Inference(float(difference.max()), difference.astype(np.float32), aligned, None, alignment,
                         projection=projection)
