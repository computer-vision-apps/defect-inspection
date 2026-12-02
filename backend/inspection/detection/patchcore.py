"""PatchCore: a bounded memory bank of normal patch features and nearest-neighbour scoring (Roth et al., 2022).

Every patch of every normal training image is a candidate. A greedy "k-center" coreset keeps a small subset that
still covers the whole cloud of normal patches. A new patch is scored by the distance to its nearest neighbour in
that bank: patches that look like nothing seen in normal images score high.
"""
from dataclasses import dataclass

import numpy as np

QUERY_CHUNK = 512


@dataclass(frozen=True)
class PatchCore:
    bank: np.ndarray  # (K, D) float32
    grid: int


def greedy_coreset(features: np.ndarray, count: int, seed: int, project: int = 128) -> np.ndarray:
    """Pick `count` row indices that are far apart from each other (greedy k-center).

    Distances are measured after a random projection to `project` dimensions, which keeps the search fast and
    approximately preserves distances (Johnson-Lindenstrauss).
    """
    total = features.shape[0]
    if not 0 < count <= total:
        raise ValueError("The coreset size must be between 1 and the number of patches")
    rng = np.random.default_rng(seed)
    if features.shape[1] > project:
        matrix = rng.standard_normal((features.shape[1], project)).astype(np.float32) / np.sqrt(project)
        points = features.astype(np.float32) @ matrix
    else:
        points = features.astype(np.float32)
    norms = np.einsum("nd,nd->n", points, points)
    chosen = np.empty(count, np.int64)
    chosen[0] = rng.integers(total)
    nearest = np.maximum(norms - 2 * points @ points[chosen[0]] + norms[chosen[0]], 0)
    for step in range(1, count):
        chosen[step] = int(nearest.argmax())
        distance = norms - 2 * points @ points[chosen[step]] + norms[chosen[step]]
        np.minimum(nearest, distance, out=nearest)
    return chosen


def patchcore_map(model: PatchCore, embedding: np.ndarray) -> np.ndarray:
    """Distance from every patch of one image (`embedding` is (P, D)) to its nearest memory-bank patch."""
    bank = model.bank
    bank_norm = np.einsum("kd,kd->k", bank, bank)
    query = embedding.astype(np.float32)
    best = np.empty(query.shape[0], np.float32)
    for start in range(0, query.shape[0], QUERY_CHUNK):
        chunk = query[start:start + QUERY_CHUNK]
        squared = np.einsum("nd,nd->n", chunk, chunk)[:, None] - 2 * chunk @ bank.T + bank_norm[None, :]
        best[start:start + QUERY_CHUNK] = np.sqrt(np.maximum(squared.min(axis=1), 0))
    return best.reshape(model.grid, model.grid)
