"""Exercise 2: Mahalanobis distance with a regularised covariance."""
import numpy as np


def mahalanobis(x: np.ndarray, mean: np.ndarray, cov: np.ndarray, epsilon: float = 0.0) -> float:
    """How many "normal standard deviations" the point `x` is from `mean`, given the covariance `cov`.

    Add `epsilon` times the identity matrix to `cov` before using it. PaDiM does this because the covariance of a
    patch position can be singular when there are fewer photos than features. Return a plain float.

    Hints: you need the inverse of the covariance, but you do not need to build it with `np.linalg.inv`.
    `np.linalg.solve(matrix, vector)` answers "what does the inverse do to this vector?" more safely.
    """
    raise NotImplementedError("Your turn: see docs/learning.md, 'Mahalanobis distance'")
