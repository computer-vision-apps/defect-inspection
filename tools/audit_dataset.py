"""Check cross-split appearance similarity after coarse affine alignment."""
from collections import Counter
from itertools import combinations

import cv2 as cv
import numpy as np

from backend.inspection.common import json_bytes
from backend.inspection.synthetic.pipeline import observe
from backend.inspection.synthetic.tray import load_dataset, read_photo


def main() -> None:
    cv.setNumThreads(1)
    catalog, manifest_hash = load_dataset()
    vectors, splits = [], []
    unusable = 0
    for asset in catalog.values():
        observation = observe(read_photo(asset))
        if observation.reason:
            unusable += 1
            continue
        image = cv.cvtColor(observation.aligned, cv.COLOR_BGR2GRAY)
        vector = cv.resize(image[49:175, 56:264], (52, 32), interpolation=cv.INTER_AREA).astype(np.float32)
        vectors.append(vector - np.median(vector))
        splits.append(asset["split"])
    counts: Counter = Counter()
    examples: dict[str, float] = {}
    threshold = 2.0
    for first, second in combinations(range(len(vectors)), 2):
        if splits[first] == splits[second]:
            continue
        pair = "/".join(sorted((splits[first], splits[second])))
        counts[pair, "compared"] += 1
        distance = float(np.abs(vectors[first] - vectors[second]).mean())
        counts[pair, "near"] += distance <= threshold
        examples[pair] = min(examples.get(pair, float("inf")), distance)
    print(json_bytes({
        "datasetSha256": manifest_hash,
        "thresholdMeanGrayLevels": threshold,
        "excludedUnalignedViews": unusable,
        "exactDuplicates": len(catalog) - len({asset["sha256"] for asset in catalog.values()}),
        "crossSplit": {pair: {"compared": counts[pair,"compared"], "nearPairs": counts[pair,"near"],
                              "closestMeanGrayLevels": examples[pair]} for pair in sorted(examples)},
    }).decode())


if __name__ == "__main__":
    main()
