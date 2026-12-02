"""The decision vocabulary shared by every detector: two thresholds, three candidate states."""

PASS = "PASS_CANDIDATE"
REVIEW = "REVIEW_REQUIRED"
DEFECT = "DEFECT_CANDIDATE"


def classify(score: float | None, low: float, high: float) -> str:
    """Scores below `low` look fine, scores from `high` up look defective, the band between needs a person.

    A missing score (for example when alignment failed) always goes to review.
    """
    if score is None or low <= score < high:
        return REVIEW
    return PASS if score < low else DEFECT
