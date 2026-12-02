"""Exercise 5: the inlier ratio of a homography."""
import numpy as np


def inlier_ratio(src: np.ndarray, dst: np.ndarray, matrix: np.ndarray, tolerance: float) -> float:
    """The fraction of point pairs where `matrix` carries the `src` point to within `tolerance` pixels of `dst`.

    `src` and `dst` have shape n x 2 and `matrix` is a 3 x 3 homography. A pair counts as an inlier when the distance
    is at most `tolerance`. Raise ValueError if the shapes disagree or there are no points.

    Hint: write each point as (x, y, 1), multiply, then divide by the third coordinate. Forgetting that division is
    the classic mistake, and the tests include a matrix that exposes it.
    """
    raise NotImplementedError("Your turn: see docs/learning.md, 'The reference model'")
