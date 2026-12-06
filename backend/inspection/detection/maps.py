"""From a coarse patch grid to a smooth map, a region of interest and a colour overlay."""
import cv2 as cv
import numpy as np

from ..common import Box

DISPLAY_LONG_SIDE = 640


def smooth(grid_map: np.ndarray, size: int, sigma: float = 4.0) -> np.ndarray:
    """Upsample a patch-grid map to size x size and blur it, as PaDiM and PatchCore do before scoring."""
    enlarged = cv.resize(grid_map.astype(np.float32), (size, size), interpolation=cv.INTER_LINEAR)
    return cv.GaussianBlur(enlarged, (0, 0), sigma)


def display_size(height: int, width: int) -> tuple[int, int]:
    """(height, width) of the photo shown to the inspector: same aspect, long side at most 640 px."""
    scale = min(1.0, DISPLAY_LONG_SIDE / max(height, width))
    return max(1, round(height * scale)), max(1, round(width * scale))


def display_base(image: np.ndarray) -> np.ndarray:
    height, width = display_size(*image.shape[:2])
    if (height, width) == image.shape[:2]:
        return image.copy()
    return cv.resize(image, (width, height), interpolation=cv.INTER_AREA)


def fit_map(anomaly_map: np.ndarray, base: np.ndarray) -> np.ndarray:
    """Resize a map to the height and width of `base`."""
    height, width = base.shape[:2]
    if anomaly_map.shape == (height, width):
        return anomaly_map
    return cv.resize(anomaly_map, (width, height), interpolation=cv.INTER_LINEAR)


def top_box(anomaly_map: np.ndarray, fraction: float = 0.6) -> Box | None:
    """Bounding box (x, y, width, height) of the hot region around the map's peak, or None for a flat map."""
    peak = float(anomaly_map.max())
    if peak <= 0:
        return None
    hot = (anomaly_map >= fraction * peak).astype(np.uint8)
    _, labels, stats, _ = cv.connectedComponentsWithStats(hot, connectivity=8)
    y, x = np.unravel_index(int(anomaly_map.argmax()), anomaly_map.shape)
    index = int(labels[y, x])
    left, top, width, height = (int(v) for v in stats[index, :4])
    return (left, top, width, height)


def overlay(base: np.ndarray, anomaly_map: np.ndarray | None, low: float, high: float,
            box: Box | None = None) -> np.ndarray:
    """Colour the map over the photo. Nothing is drawn below the pass threshold, so a good part stays clear.

    Heat starts at 60% of `low`, so places that nearly reach the review band show faintly, and reaches full
    colour at 1.4 times `high`.
    """
    picture = base.copy()
    if anomaly_map is not None and high > 0:
        start = 0.6 * low
        end = max(1.4 * high, start + 1e-6)
        strength = np.clip((anomaly_map - start) / (end - start), 0, 1)
        colors = cv.applyColorMap((strength * 255).astype(np.uint8), cv.COLORMAP_INFERNO)
        alpha = (0.65 * strength)[..., None].astype(np.float32)
        picture = (picture * (1 - alpha) + colors * alpha).astype(np.uint8)
    if box is not None:
        x, y, w, h = box
        cv.rectangle(picture, (x, y), (x + w - 1, y + h - 1), (20, 20, 20), 3, cv.LINE_8)
        cv.rectangle(picture, (x, y), (x + w - 1, y + h - 1), (255, 255, 255), 1, cv.LINE_8)
    return picture
