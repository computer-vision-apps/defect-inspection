"""Exercise 1: AUROC from scores and labels."""


def auroc(scores: list[float], labels: list[int]) -> float:
    """The probability that a random defective photo (label 1) scores higher than a random good photo (label 0).

    A pair with equal scores counts as half a win. Raise ValueError if there is no good photo or no defective photo,
    or if the two lists have different lengths.

    Hints: you can count the winning pairs directly, or sort once and use ranks. Either way, think about what should
    happen to the answer if every score is multiplied by 10.
    """
    raise NotImplementedError("Your turn: see docs/learning.md, 'ROC and AUROC'")
