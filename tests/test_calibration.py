"""Choosing default thresholds from validation scores, including a model that produced no scores at all."""
import json
from pathlib import Path

from backend.inspection.categories import Artifacts
from tools.calibrate import default_policy
from tools.demo_category import CATEGORY, MODEL, build_artifacts, build_dataset


def test_a_policy_is_chosen_and_counted_on_the_validation_scores():
    scores = [0.02, 0.03, 0.05, 0.04, 0.4, 0.5, 0.6]
    defect = [False, False, False, False, True, True, True]
    chosen = default_policy(scores, defect)
    assert chosen is not None and 0.05 <= chosen["low"] <= chosen["high"] <= 0.4
    counts = chosen["counts"]
    assert (counts["falseAccepts"], counts["falseRejects"], counts["total"]) == (0, 0, 7)


def test_a_model_without_any_score_gets_no_policy_instead_of_failing():
    assert default_policy([None, None, None], [False, True, False]) is None


def test_missing_scores_count_as_review_in_the_chosen_policy():
    chosen = default_policy([0.02, None, 0.5, 0.6], [False, False, True, True])
    assert chosen is not None
    assert chosen["counts"]["unscored"] == 1 and chosen["counts"]["reviewRequired"] >= 1


def test_the_app_does_not_offer_a_model_that_has_no_default_policy(tmp_path: Path):
    root = build_artifacts(tmp_path / "artifacts", build_dataset(tmp_path / "data"))
    assert [entry.version for entry in Artifacts(root).usable(CATEGORY)] == [MODEL]
    path = root / CATEGORY / "validation.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["models"][MODEL]["default"] = None
    path.write_text(json.dumps(body), encoding="utf-8")
    assert Artifacts(root).usable(CATEGORY) == []
