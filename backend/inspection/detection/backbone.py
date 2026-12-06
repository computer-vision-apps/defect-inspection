"""Preprocessing and the ONNX feature extractor shared by fitting and serving.

The network is a torchvision ResNet-18 with ImageNet weights, exported once by `tools/fit_backbone.py`. Serving
needs only onnxruntime. The file's SHA-256 is checked before onnxruntime reads it.
"""
from pathlib import Path

import cv2 as cv
import numpy as np
import onnxruntime as ort

from ..common import digest

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
MAX_MODEL_BYTES = 200 * 1024 * 1024


def preprocess(image: np.ndarray, size: int) -> np.ndarray:
    """Resize a BGR photo to size x size and return a normalized float32 array of shape (3, size, size)."""
    if image.ndim != 3 or image.shape[2] != 3 or image.dtype != np.uint8:
        raise ValueError("Expected a 3-channel uint8 image")
    interpolation = cv.INTER_AREA if min(image.shape[:2]) > size else cv.INTER_LINEAR
    rgb = cv.cvtColor(cv.resize(image, (size, size), interpolation=interpolation), cv.COLOR_BGR2RGB)
    scaled = (rgb.astype(np.float32) / 255.0 - MEAN) / STD
    return np.ascontiguousarray(scaled.transpose(2, 0, 1))


def resized_bgr(image: np.ndarray, size: int) -> np.ndarray:
    interpolation = cv.INTER_AREA if min(image.shape[:2]) > size else cv.INTER_LINEAR
    return cv.resize(image, (size, size), interpolation=interpolation)


class OnnxBackbone:
    """Runs the exported network and returns the three feature maps (layer1, layer2, layer3)."""

    def __init__(self, path: Path, expected_sha256: str, threads: int = 0):
        raw = path.read_bytes() if path.stat().st_size <= MAX_MODEL_BYTES else b""
        if not raw or digest(raw) != expected_sha256:
            raise ValueError("Backbone file is missing, too large, or does not match its recorded SHA-256")
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.log_severity_level = 3
        self.session = ort.InferenceSession(raw, options, providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        self.sha256 = expected_sha256

    def features(self, batch: np.ndarray) -> list[np.ndarray]:
        """`batch` has shape (N, 3, S, S). Returns arrays of shape (N, C, H, W) for each layer."""
        outputs = self.session.run(None, {self.input_name: np.ascontiguousarray(batch, dtype=np.float32)})
        return [np.asarray(value) for value in outputs]
