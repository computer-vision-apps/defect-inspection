"""Exercise 4: choose a threshold for a target false-accept rate, and count the review band."""


def choose_low_threshold(defect_scores: list[float], max_false_accept_rate: float) -> float:
    """The largest `low` such that at most `max_false_accept_rate` of the defective scores are below it.

    A defective photo with a score below `low` is called a pass candidate, which is a false accept. Return
    `math.inf` when every defective score may fall below it. Raise ValueError for an empty list or a rate outside
    0 to 1.

    Hint: if the rate allows k of the n defective photos to slip through, `low` can rise until the (k + 1)th
    smallest defective score. Beware of floating point: 0.29 * 100 is 28.999999999999996, not 29.
    """
    raise NotImplementedError("Your turn: see docs/learning.md, 'Two thresholds and a review band'")


def review_share(scores: list[float | None], low: float, high: float) -> float:
    """The fraction of photos that need a person: scores from `low` up to but not including `high`, plus every
    photo that has no score (None)."""
    raise NotImplementedError("Your turn: see docs/learning.md, 'Two thresholds and a review band'")

