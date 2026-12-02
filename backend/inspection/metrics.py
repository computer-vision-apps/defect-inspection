"""Three-way decision accounting with object, view and localization denominators."""
from collections import Counter
from statistics import mean

from .vision import DEFECT, PASS, REVIEW, classify

DECISIONS = (PASS, REVIEW, DEFECT)
PRIORITY = {PASS: 0, REVIEW: 1, DEFECT: 2}


def overlap(first: list[int] | tuple[int, ...], second: list[int] | tuple[int, ...]) -> float:
    x, y, w, h = first
    a, b, bw, bh = second
    intersection = max(0, min(x+w, a+bw)-max(x, a)) * max(0, min(y+h, b+bh)-max(y, b))
    return intersection / (w*h + bw*bh - intersection)


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def tally(rows: list[dict]) -> dict:
    labels = dict(Counter(row["label"] for row in rows))
    matrix = {label: {state: 0 for state in DECISIONS} for label in ("acceptable", "missing_insert", "surface_damage")}
    for row in rows:
        matrix[row["label"]][row["candidate"]] += 1
    good = labels.get("acceptable", 0)
    bad = len(rows) - good
    fa = sum(counts[PASS] for label, counts in matrix.items() if label != "acceptable")
    fr = matrix["acceptable"][DEFECT]
    tp = sum(counts[DEFECT] for label, counts in matrix.items() if label != "acceptable")
    review = sum(counts[REVIEW] for counts in matrix.values())
    return {
        "total": len(rows), "acceptable": good, "defective": bad, "falseAccepts": fa, "falseRejects": fr,
        "reviewRequired": review, "falseAcceptRate": ratio(fa, bad), "falseRejectRate": ratio(fr, good),
        "reviewRate": ratio(review, len(rows)), "precision": ratio(tp, tp+fr), "recall": ratio(tp, bad),
        "matrix": matrix, "unusableViews": sum(row.get("reason") is not None for row in rows),
    }


def objects(rows: list[dict]) -> list[dict]:
    grouped: dict[str, dict] = {}
    for row in rows:
        prior = grouped.get(row["objectId"])
        if prior is None or PRIORITY[row["candidate"]] > PRIORITY[prior["candidate"]]:
            grouped[row["objectId"]] = {**row, "reason": None}
    return list(grouped.values())


def apply_thresholds(rows: list[dict], low: float, high: float) -> list[dict]:
    return [{**row, "candidate": classify(row["score"], low, high)} for row in rows]


def threshold_options(rows: list[dict]) -> tuple[dict, list[dict]]:
    scores = sorted({0., 1., *(row["score"] for row in rows if row["score"] is not None)})
    edges = sorted({0., 1., *((a+b)/2 for a, b in zip(scores, scores[1:], strict=False))})
    # Two independent boundaries, priced per view on validation only.
    results = []
    for low in edges:
        for high in edges:
            if low > high:
                continue
            stats = tally(apply_thresholds(rows, low, high))
            results.append({"low": low, "high": high, **stats})
    def pick(fa: int, fr: int, review: int) -> dict:
        return min(results, key=lambda row: (
            fa*row["falseAccepts"]+fr*row["falseRejects"]+review*row["reviewRequired"],
            row["falseAccepts"], row["falseRejects"], row["reviewRequired"], row["high"]-row["low"],
            row["low"], row["high"],
        ))
    selected = pick(6, 3, 1)
    return selected, [{"policy": "selected", **selected}, {"policy": "review_light", **pick(6, 3, 4)},
                      {"policy": "review_first", **pick(12, 8, 1)}, {
                          "policy": "single_cut", "low": .15, "high": .15,
                          **tally(apply_thresholds(rows, .15, .15)),
                      }]


def localization(rows: list[dict]) -> dict:
    labeled = [row for row in rows if row["box"] is not None]
    scores = [overlap(row["box"], row["predictedBox"])
              for row in labeled if row.get("predictedBox") is not None]
    return {
        "annotatedDefectiveViews": len(labeled), "localizedViews": len(scores),
        "meanIouWhenLocalized": mean(scores) if scores else None,
        "meanIouIncludingMisses": sum(scores)/len(labeled) if labeled else None,
        "iouAtLeastHalf": sum(score >= .5 for score in scores),
    }
