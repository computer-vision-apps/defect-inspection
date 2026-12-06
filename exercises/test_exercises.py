"""Tests for the exercises. They fail until you implement the functions.

    python -m pytest -m exercise exercises -v
"""
import math

import numpy as np
import pytest

from exercises.auroc import auroc
from exercises.coreset import greedy_coreset
from exercises.homography import inlier_ratio
from exercises.mahalanobis import mahalanobis
from exercises.thresholds import choose_low_threshold, review_share

pytestmark = pytest.mark.exercise


# 1. AUROC -------------------------------------------------------------------------------------------------------
def test_auroc_of_the_worked_example_is_three_quarters():
    # Defective photos score 0.35 and 0.8, good ones 0.1 and 0.4. Of the four (defective, good) pairs, three are won.
    assert auroc([0.1, 0.4, 0.35, 0.8], [0, 0, 1, 1]) == pytest.approx(0.75)


def test_auroc_is_one_for_a_perfect_ranking_and_zero_for_a_reversed_one():
    assert auroc([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1]) == pytest.approx(1.0)
    assert auroc([0.9, 0.8, 0.2, 0.1], [0, 0, 1, 1]) == pytest.approx(0.0)


def test_tied_scores_count_as_half_a_win():
    assert auroc([0.5, 0.5, 0.5, 0.5], [0, 1, 0, 1]) == pytest.approx(0.5)
    assert auroc([1, 2, 2, 3], [0, 0, 1, 1]) == pytest.approx(0.875)


def test_auroc_depends_only_on_the_order_of_the_scores():
    rng = np.random.default_rng(5)
    scores, labels = rng.normal(size=60), rng.integers(0, 2, 60)
    assert auroc(list(scores), list(labels)) == pytest.approx(auroc(list(np.exp(3 * scores)), list(labels)))


def test_auroc_needs_both_kinds_of_photo_and_matching_lengths():
    with pytest.raises(ValueError):
        auroc([0.1, 0.2], [0, 0])
    with pytest.raises(ValueError):
        auroc([0.1, 0.2], [1, 1])
    with pytest.raises(ValueError):
        auroc([0.1, 0.2, 0.3], [0, 1])


# 2. Mahalanobis distance ----------------------------------------------------------------------------------------
def test_with_an_identity_covariance_it_is_the_ordinary_distance():
    assert mahalanobis(np.array([3.0, 4.0]), np.zeros(2), np.eye(2)) == pytest.approx(5.0)


def test_a_direction_with_more_spread_counts_for_less():
    cov = np.diag([4.0, 1.0])
    assert mahalanobis(np.array([2.0, 1.0]), np.zeros(2), cov) == pytest.approx(math.sqrt(2))
    assert mahalanobis(np.array([2.0, 0.0]), np.zeros(2), cov) == pytest.approx(1.0)


def test_epsilon_is_added_to_the_diagonal_before_inverting():
    # diag(4, 1) + 1 * I = diag(5, 2), so the squared distance of (2, 1) is 4/5 + 1/2.
    assert mahalanobis(np.array([2.0, 1.0]), np.zeros(2), np.diag([4.0, 1.0]), epsilon=1.0) == pytest.approx(
        math.sqrt(1.3))


def test_epsilon_makes_a_singular_covariance_usable_and_the_mean_is_subtracted_first():
    singular = np.array([[1.0, 1.0], [1.0, 1.0]])  # two features that always move together
    off_axis = mahalanobis(np.array([1.0, -1.0]), np.zeros(2), singular, epsilon=0.01)
    assert off_axis == pytest.approx(math.sqrt(200.0), rel=1e-6)  # breaking the pattern is very unusual
    assert mahalanobis(np.array([5.0, 7.0]), np.array([5.0, 7.0]), singular, epsilon=0.01) == pytest.approx(0.0)
    assert isinstance(off_axis, float)


# 3. Greedy coreset ----------------------------------------------------------------------------------------------
def test_the_coreset_reaches_for_the_far_away_points_first():
    line = np.array([[0.0], [1.0], [2.0], [10.0], [11.0], [20.0]])
    assert greedy_coreset(line, 3, start=0) == [0, 5, 3]


def test_the_coreset_uses_the_distance_to_the_nearest_chosen_point():
    corners = np.array([[0, 0], [0, 1], [10, 0], [10, 1], [5, 5]], dtype=float)
    assert greedy_coreset(corners, 3, start=0) == [0, 3, 4]


def test_asking_for_every_point_returns_every_point_once():
    points = np.random.default_rng(1).normal(size=(12, 3))
    chosen = greedy_coreset(points, 12, start=4)
    assert chosen[0] == 4 and sorted(chosen) == list(range(12))


def test_the_coreset_size_must_be_between_one_and_the_number_of_points():
    points = np.zeros((4, 2))
    for bad in (0, 5, -1):
        with pytest.raises(ValueError):
            greedy_coreset(points, bad)


# 4. Thresholds --------------------------------------------------------------------------------------------------
DEFECTS = [0.5, 0.6, 0.7, 0.8, 0.9]


def test_the_threshold_rises_until_the_allowed_number_of_defects_slips_through():
    assert choose_low_threshold(DEFECTS, 0.0) == pytest.approx(0.5)  # nothing is allowed below it
    assert choose_low_threshold(DEFECTS, 0.2) == pytest.approx(0.6)  # one of five may be below it
    assert choose_low_threshold(DEFECTS, 0.4) == pytest.approx(0.7)
    assert choose_low_threshold(DEFECTS, 0.99) == pytest.approx(0.9)


def test_with_no_limit_every_defect_may_slip_through_and_the_input_order_does_not_matter():
    assert choose_low_threshold(DEFECTS, 1.0) == math.inf
    assert choose_low_threshold(list(reversed(DEFECTS)), 0.2) == pytest.approx(0.6)


def test_a_threshold_cannot_be_chosen_from_nothing_or_from_a_rate_that_is_not_a_rate():
    for scores, rate in (([], 0.1), (DEFECTS, -0.1), (DEFECTS, 1.5)):
        with pytest.raises(ValueError):
            choose_low_threshold(scores, rate)


def test_the_review_band_is_low_inclusive_high_exclusive_and_unscored_photos_always_go_to_review():
    scores = [0.1, 0.4, 0.5, 0.7, 0.9, None]
    assert review_share(scores, low=0.4, high=0.9) == pytest.approx(4 / 6)  # 0.4, 0.5, 0.7 and the missing score
    assert review_share(scores, low=0.0, high=0.0) == pytest.approx(1 / 6)  # an empty band: only the missing score


# 5. Homography inlier ratio -------------------------------------------------------------------------------------
SHIFT = np.array([[1.0, 0.0, 5.0], [0.0, 1.0, -3.0], [0.0, 0.0, 1.0]])


def test_two_of_three_matches_agree_with_the_shift():
    src = np.array([[0.0, 0.0], [10.0, 10.0], [20.0, 5.0]])
    dst = np.array([[5.0, -3.0], [15.0, 7.0], [100.0, 100.0]])
    assert inlier_ratio(src, dst, SHIFT, tolerance=1.0) == pytest.approx(2 / 3)


def test_a_distance_exactly_equal_to_the_tolerance_counts_as_an_inlier():
    src, dst = np.array([[0.0, 0.0]]), np.array([[3.0, 4.0]])
    assert inlier_ratio(src, dst, np.eye(3), tolerance=5.0) == pytest.approx(1.0)
    assert inlier_ratio(src, dst, np.eye(3), tolerance=4.99) == pytest.approx(0.0)


def test_the_third_coordinate_is_divided_out():
    twice_identity = 2 * np.eye(3)  # the same transform as the identity, written with a scale of 2
    src = np.array([[1.0, 1.0], [4.0, 2.0]])
    assert inlier_ratio(src, src.copy(), twice_identity, tolerance=1e-9) == pytest.approx(1.0)


def test_mismatched_or_empty_inputs_are_refused():
    with pytest.raises(ValueError):
        inlier_ratio(np.zeros((2, 2)), np.zeros((3, 2)), np.eye(3), 1.0)
    with pytest.raises(ValueError):
        inlier_ratio(np.zeros((0, 2)), np.zeros((0, 2)), np.eye(3), 1.0)
