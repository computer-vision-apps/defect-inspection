"""Turn backbone feature maps into one vector per image patch.

`features` is the list `[layer1, layer2, layer3]` of arrays shaped (N, C, H, W). Both builders return an array
shaped (N, P, D): P = grid * grid patch positions and D channels per position.
"""
import cv2 as cv
import numpy as np


def to_grid(maps: np.ndarray, grid: int) -> np.ndarray:
    """Average-pool or repeat a (N, C, H, W) array so its spatial size becomes grid x grid."""
    height = maps.shape[2]
    if height > grid:
        factor, remainder = divmod(height, grid)
        if remainder:
            raise ValueError(f"Cannot pool {height} cells down to {grid}")
        n, c, _, w = maps.shape
        return maps.reshape(n, c, grid, factor, grid, w // grid).mean(axis=(3, 5))
    if height < grid:
        factor, remainder = divmod(grid, height)
        if remainder:
            raise ValueError(f"Cannot repeat {height} cells up to {grid}")
        return np.repeat(np.repeat(maps, factor, axis=2), factor, axis=3)
    return maps


def box3(maps: np.ndarray) -> np.ndarray:
    """3x3 average of each cell with its neighbours (zero padded), PatchCore's local aggregation."""
    padded = np.pad(maps, ((0, 0), (0, 0), (1, 1), (1, 1)))
    h, w = maps.shape[2:]
    total = np.zeros_like(maps)
    for dy in range(3):
        for dx in range(3):
            total += padded[:, :, dy:dy + h, dx:dx + w]
    return total / 9.0


def resize_bilinear(maps: np.ndarray, grid: int) -> np.ndarray:
    if maps.shape[2] == grid:
        return maps
    out = [cv.resize(m.transpose(1, 2, 0), (grid, grid), interpolation=cv.INTER_LINEAR).transpose(2, 0, 1)
           for m in maps]
    return np.stack(out)


def flatten(maps: np.ndarray) -> np.ndarray:
    n, c, h, w = maps.shape
    return np.ascontiguousarray(maps.reshape(n, c, h * w).transpose(0, 2, 1))


def padim_embedding(features: list[np.ndarray], grid: int) -> np.ndarray:
    """Concatenate layers 1-3 at the grid resolution (PaDiM)."""
    return flatten(np.concatenate([to_grid(layer, grid) for layer in features], axis=1))


def patchcore_embedding(features: list[np.ndarray], grid: int) -> np.ndarray:
    """Locally aggregated layers 2 and 3 at the grid resolution (PatchCore)."""
    middle, deep = (resize_bilinear(box3(layer), grid) for layer in features[1:3])
    return flatten(np.concatenate([middle, deep], axis=1))
