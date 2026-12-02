"""AUROC and threshold selection checked against brute-force definitions."""
import itertools

import numpy as np
import pytest

from backend.inspection import policy, ranking


def brute_auroc(scores, defects):
    wins = ties = 0
    pairs = [(d, g) for d in scores[defects] for g in scores[~defects]]
    for d, g in pairs:
        wins += d > g
        ties += d == g
    return (wins + 0.5 * ties) / len(pairs)


def test_auroc_matches_the_pairwise_definition_with_ties():
    rng = np.random.default_rng(3)
    for _ in range(25):
        scores = np.round(rng.normal(size=40), 1)  # rounding creates ties
        defects = rng.random(40) < 0.4
        if defects.all() or not defects.any():
            continue
        assert ranking.auroc(scores, defects) == pytest.approx(brute_auroc(scores, defects))


def test_auroc_extremes_and_degenerate_input():
    assert ranking.auroc(np.array([.1, .2, .8, .9]), np.array([0, 0, 1, 1])) == 1.0
    assert ranking.auroc(np.array([.9, .8, .2, .1]), np.array([0, 0, 1, 1])) == 0.0
    assert ranking.auroc(np.array([.5, .5, .5, .5]), np.array([0, 0, 1, 1])) == 0.5
    assert ranking.auroc(np.array([.1, .2]), np.array([0, 0])) is None


def test_roc_curve_runs_from_corner_to_corner():
    fpr, tpr = ranking.roc_points(np.array([.1, .4, .35, .8]), np.array([0, 0, 1, 1]))
    assert (fpr[0], tpr[0], fpr[-1], tpr[-1]) == (0, 0, 1, 1)
    area = np.trapezoid(tpr, fpr)
    assert area == pytest.approx(ranking.auroc(np.array([.1, .4, .35, .8]), np.array([0, 0, 1, 1])))


def test_count_boundaries_and_missing_scores():
    scores = [.1, .2, .2, .5, None]
    defects = [True, False, True, False, True]
    result = policy.count(scores, defects, low=.2, high=.5)
    # .1 defective -> pass (false accept); .2 good and .2 defective -> review; .5 good -> defect (false reject)
    assert (result.false_accepts, result.false_rejects, result.review, result.unscored) == (1, 1, 3, 1)
    assert result.as_dict()["falseAcceptRate"] == 1 / 3
    assert policy.count([], [], 0, 1).as_dict()["falseAcceptRate"] is None
    with pytest.raises(ValueError):
        policy.count([.1], [True], .5, .2)
    with pytest.raises(ValueError):
        policy.count([.1], [True, False], .1, .2)


def test_sweep_agrees_with_direct_counting_for_every_threshold_pair():
    rng = np.random.default_rng(5)
    scores = np.round(rng.random(30), 2).tolist()
    defects = (rng.random(30) < .4).tolist()
    table = policy.sweep(scores, defects)
    grid = table["grid"]
    for i, j in itertools.product(range(grid.size), repeat=2):
        if not table["valid"][i, j]:
            continue
        direct = policy.count(scores, defects, grid[i], grid[j])
        assert (table["falseAccepts"][i, j], table["falseRejects"][i, j], table["review"][i, j]) == (
            direct.false_accepts, direct.false_rejects, direct.review)


def test_choose_separates_perfectly_separable_scores_without_review():
    scores = [.1, .12, .15, .8, .85, .9]
    defects = [False, False, False, True, True, True]
    low, high = policy.choose(scores, defects)
    result = policy.count(scores, defects, low, high)
    assert (result.false_accepts, result.false_rejects) == (0, 0)
    assert result.review == 0


def test_choose_sends_overlapping_scores_to_review_rather_than_guessing():
    # The good part at .57 scores above the defective part at .55, so no single cut separates them.
    scores = [.1, .2, .57, .55, .6, .9]
    defects = [False, False, False, True, True, True]
    low, high = policy.choose(scores, defects, costs=(10, 10, 1))
    result = policy.count(scores, defects, low, high)
    assert (result.false_accepts, result.false_rejects) == (0, 0)
    assert result.review == 2
