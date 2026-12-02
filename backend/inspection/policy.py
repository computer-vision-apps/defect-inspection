"""Two-threshold decision policies: choose them on validation scores and count what they would have done.

A policy is a pair `low <= high`. A score below `low` is a pass candidate, from `high` up is a defect candidate,
and the band in between needs a person. Counting works on plain score lists so the same code serves the
threshold explorer, the saved policies and the evaluation report.
"""
from dataclasses import dataclass

import numpy as np

# Cost of one wrong or deferred decision, used only to pick the default policy on validation data.
DEFAULT_COSTS = (6, 3, 1)  # false accept, false reject, sent to review


@dataclass(frozen=True)
class Counts:
    total: int
    good: int
    defective: int
    false_accepts: int  # defective parts that were called pass candidates
    false_rejects: int  # good parts that were called defect candidates
    review: int  # all parts in the review band, good or defective
    unscored: int = 0  # parts without a score (always sent to review)

    def as_dict(self) -> dict:
        def rate(n: int, d: int) -> float | None:
            return n / d if d else None
        return {"total": self.total, "good": self.good, "defective": self.defective,
                "falseAccepts": self.false_accepts, "falseRejects": self.false_rejects,
                "reviewRequired": self.review, "unscored": self.unscored,
                "falseAcceptRate": rate(self.false_accepts, self.defective),
                "falseRejectRate": rate(self.false_rejects, self.good),
                "reviewRate": rate(self.review, self.total)}


def check_thresholds(low: float, high: float) -> None:
    if not (np.isfinite(low) and np.isfinite(high) and 0 <= low <= high):
        raise ValueError("Thresholds must be finite numbers with 0 <= low <= high")


def count(scores: list[float | None], is_defect: list[bool], low: float, high: float) -> Counts:
    """Decisions of the policy (low, high) on a list of scores. A missing score counts as review."""
    if len(scores) != len(is_defect):
        raise ValueError("Scores and labels must have the same length")
    check_thresholds(low, high)
    fa = fr = review = unscored = 0
    for score, defect in zip(scores, is_defect, strict=True):
        if score is None:
            review += 1
            unscored += 1
        elif score < low:
            fa += defect
        elif score >= high:
            fr += not defect
        else:
            review += 1
    return Counts(len(scores), sum(not d for d in is_defect), sum(is_defect), fa, fr, review, unscored)


def edges(scores: np.ndarray) -> np.ndarray:
    """Candidate thresholds: just below the lowest score, midway between neighbours, just above the highest."""
    ordered = np.unique(scores)
    midpoints = (ordered[:-1] + ordered[1:]) / 2
    floor = max(0.0, min(ordered[0] * 0.99, ordered[0] - 1e-9))
    return np.r_[floor, midpoints, ordered[-1] * 1.01 + 1e-9]


def sweep(scores: list[float], is_defect: list[bool]) -> dict[str, np.ndarray]:
    """Counts for every pair of candidate thresholds at once. Tables are indexed [low, high]."""
    s = np.asarray(scores, dtype=np.float64)
    y = np.asarray(is_defect, dtype=bool)
    grid = edges(s)
    n = grid.size
    below_defect = np.searchsorted(np.sort(s[y]), grid, side="left")  # defective parts under each threshold
    below_good = np.searchsorted(np.sort(s[~y]), grid, side="left")
    below_all = below_defect + below_good
    return {
        "grid": grid,
        "falseAccepts": np.repeat(below_defect[:, None], n, axis=1),
        "falseRejects": np.repeat((int((~y).sum()) - below_good)[None, :], n, axis=0),
        "review": below_all[None, :] - below_all[:, None],
        "valid": grid[:, None] <= grid[None, :],
    }


def choose(scores: list[float], is_defect: list[bool],
           costs: tuple[int, int, int] = DEFAULT_COSTS) -> tuple[float, float]:
    """The thresholds with the lowest total cost on these scores.

    Ties prefer fewer false accepts, then fewer false rejects, then fewer reviews, then a narrower review band.
    """
    table = sweep(scores, is_defect)
    fa_cost, fr_cost, review_cost = costs
    total = fa_cost * table["falseAccepts"] + fr_cost * table["falseRejects"] + review_cost * table["review"]
    total = np.where(table["valid"], total, np.iinfo(np.int64).max)
    grid = table["grid"]
    width = grid[None, :] - grid[:, None]
    order = np.lexsort((width.ravel(), table["review"].ravel(), table["falseRejects"].ravel(),
                        table["falseAccepts"].ravel(), total.ravel()))
    low_index, high_index = divmod(int(order[0]), grid.size)
    return float(grid[low_index]), float(grid[high_index])
