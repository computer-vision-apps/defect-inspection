"""Ranking metrics: how well scores separate defective from good, regardless of any threshold."""
import numpy as np


def auroc(scores: np.ndarray, is_defect: np.ndarray) -> float | None:
    """Probability that a random defective example scores higher than a random good one (ties count half).

    Equals the area under the ROC curve. Returns None when only one class is present.
    """
    s = np.asarray(scores, dtype=np.float64).ravel()
    y = np.asarray(is_defect, dtype=bool).ravel()
    positives = int(y.sum())
    negatives = y.size - positives
    if positives == 0 or negatives == 0:
        return None
    _, inverse, counts = np.unique(s, return_inverse=True, return_counts=True)
    last = np.cumsum(counts)
    average_rank = last - (counts - 1) / 2.0  # ranks start at 1; tied scores share their average rank
    rank_sum = average_rank[inverse][y].sum()
    return float((rank_sum - positives * (positives + 1) / 2.0) / (positives * negatives))


def roc_points(scores: np.ndarray, is_defect: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """False-accept and true-detect rates for every threshold, from "flag everything" to "flag nothing"."""
    s = np.asarray(scores, dtype=np.float64)
    y = np.asarray(is_defect, dtype=bool)
    order = np.argsort(-s, kind="mergesort")
    s, y = s[order], y[order]
    last_of_tie = np.r_[s[1:] != s[:-1], True]
    true_pos = np.cumsum(y)[last_of_tie]
    false_pos = np.cumsum(~y)[last_of_tie]
    positives, negatives = max(int(y.sum()), 1), max(int((~y).sum()), 1)
    return np.r_[0.0, false_pos / negatives], np.r_[0.0, true_pos / positives]
