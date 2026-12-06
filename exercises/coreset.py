"""Exercise 3: greedy coreset selection (greedy k-center)."""
import numpy as np


def greedy_coreset(points: np.ndarray, count: int, start: int = 0) -> list[int]:
    """Choose `count` row indices of `points` (shape n x d) that cover the cloud well.

    Begin with the row `start`. Then repeat: add the point that is farthest from every point chosen so far (its
    distance to the nearest chosen point is the largest). Break ties by taking the lowest index. Return the indices
    in the order they were chosen. Raise ValueError unless 1 <= count <= n.

    Hints: keep one array with each point's distance to its nearest chosen point and update it after every pick,
    instead of recomputing all distances each time. That is what makes PatchCore's fit affordable.
    """
    raise NotImplementedError("Your turn: see docs/learning.md, 'Nearest neighbours and coresets'")
