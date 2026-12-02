"""PaDiM: a Gaussian per patch position, fitted on normal images only (Defard et al., 2020).

For every position the model keeps the mean feature vector and the inverse covariance of the normal images.
A new patch is scored by its Mahalanobis distance to that Gaussian: how many "normal standard deviations" it is
away from what this position usually looks like.
"""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Padim:
    channels: np.ndarray  # (D,) indices of the kept feature channels
    mean: np.ndarray  # (P, D) float32
    precision: np.ndarray  # (P, D, D) float32 inverse covariance
    grid: int


class PadimAccumulator:
    """Streams normal-image embeddings in batches so the full training set never sits in memory."""

    def __init__(self, positions: int, dims: int):
        self.count = 0
        self.total = np.zeros((positions, dims), np.float64)
        self.outer = np.zeros((positions, dims, dims), np.float64)

    def update(self, batch: np.ndarray) -> None:
        """`batch` is (B, P, D)."""
        x = batch.astype(np.float64)
        self.count += x.shape[0]
        self.total += x.sum(axis=0)
        self.outer += np.einsum("bpd,bpe->pde", x, x)

    def finish(self, channels: np.ndarray, grid: int, epsilon: float = 0.01) -> Padim:
        if self.count < 2:
            raise ValueError("PaDiM needs at least two normal images")
        mean = self.total / self.count
        cov = (self.outer - self.count * np.einsum("pd,pe->pde", mean, mean)) / (self.count - 1)
        cov += epsilon * np.eye(cov.shape[1])
        return Padim(channels.astype(np.int32), mean.astype(np.float32),
                     np.linalg.inv(cov).astype(np.float32), grid)


def choose_channels(total: int, keep: int, seed: int) -> np.ndarray:
    """A fixed random subset of channels. PaDiM shows this loses little accuracy and shrinks the model."""
    rng = np.random.default_rng(seed)
    return np.sort(rng.choice(total, size=min(keep, total), replace=False)).astype(np.int32)


def padim_map(model: Padim, embedding: np.ndarray) -> np.ndarray:
    """Mahalanobis distance for every patch of one image: `embedding` is (P, D_all); returns (grid, grid)."""
    diff = embedding[:, model.channels].astype(np.float32) - model.mean
    squared = np.einsum("pd,pde,pe->p", diff, model.precision, diff, optimize=True)
    return np.sqrt(np.maximum(squared, 0.0)).reshape(model.grid, model.grid).astype(np.float32)
