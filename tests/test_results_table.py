"""The results table in the README is generated from the evaluation reports, never typed by hand."""
import pytest

from tools.results_table import MARKERS, render, replace_block

COUNTS = {"total": 58, "good": 14, "defective": 44, "falseAccepts": 0, "falseRejects": 2, "reviewRequired": 3}


def report(category: str = "mvtec-bottle", models: dict | None = None) -> dict:
    default = {"padim-r18-v1": {"family": "padim", "imageAuroc": 0.99512, "pixelAuroc": 0.9819,
                                "operatingPoint": COUNTS, "latency": {"p50Ms": 29.4, "p95Ms": 41.0}}}
    return {"category": category, "dataset": "mvtec", "datasetCategory": category.split("-", 1)[1],
            "license": "CC BY-NC-SA 4.0", "evaluatedAt": "2026-12-01T21:06:00+00:00", "testImages": 58,
            "models": models or default}


def test_each_model_becomes_one_row_with_counts_and_their_denominators():
    table = render([report()])
    rows = [line for line in table.splitlines() if line.startswith("| bottle")]
    assert rows == ["| bottle (MVTec AD) | PaDiM | 0.995 | 0.982 | – | 0/44 | 2/14 | 3/58 | 29 ms |"]
    assert table.splitlines()[0].startswith("| Part | Model | Image AUROC | Pixel AUROC |")


def test_unscored_images_and_missing_pixel_masks_remain_visible_beside_rankings():
    fixture = report()
    model = fixture["models"]["padim-r18-v1"]
    model["unscored"] = 52
    model["scoreCoverage"] = {"defective": 5, "good": 1, "pixelMasks": 4, "pixelGood": 1}
    fixture["skippedModels"] = {"reference-orb-v1": {"family": "reference", "reason": "no_validation_policy"}}
    table = render([fixture])
    assert "0.995 (5/44 def., 1/14 good)" in table
    assert "0.982 (4/44 masks, 1/14 good)" in table
    assert "52/58" in table
    assert "No validation policy" in table


def test_rows_are_sorted_by_part_then_model_and_a_missing_score_is_shown_as_a_dash():
    flat = report("visa-pcb1", {"reference-orb-v1": {"family": "reference", "imageAuroc": None, "pixelAuroc": None,
                                                      "operatingPoint": COUNTS,
                                                      "latency": {"p50Ms": 41.6, "p95Ms": 50.0}}})
    flat["dataset"] = "visa"
    lines = [line for line in render([flat, report()]).splitlines() if line.startswith("| ")][2:]
    assert [line.split("|")[1].strip() for line in lines] == ["bottle (MVTec AD)", "pcb1 (VisA)"]
    assert " – | – |" in lines[1] and "| Reference difference |" in lines[1]


def test_only_the_marked_block_of_a_document_is_replaced():
    start, end = MARKERS
    text = f"before\n{start}\nold table\n{end}\nafter\n"
    assert replace_block(text, "NEW") == f"before\n{start}\nNEW\n{end}\nafter\n"
    with pytest.raises(ValueError, match="markers"):
        replace_block("no markers here", "NEW")
