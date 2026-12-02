"""Fit and calibrate every model of one or more categories, one after another.

    python -m tools.pipeline visa pcb1 capsules
    python -m tools.pipeline mvtec bottle screw metal_nut carpet

Evaluation on the frozen test split is a separate, deliberate step (`python -m tools.evaluate`).
"""
import argparse
from pathlib import Path

from backend.inspection.categories import ARTIFACTS
from backend.inspection.common import ROOT
from tools.calibrate import calibrate
from tools.data.sources import DATA_ROOT
from tools.fit import MODELS, fit_category


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("dataset", choices=("visa", "mvtec"))
    parser.add_argument("categories", nargs="+")
    parser.add_argument("--models", nargs="+", choices=list(MODELS), default=list(MODELS))
    parser.add_argument("--data-root", type=Path, default=ROOT / DATA_ROOT)
    parser.add_argument("--artifacts", type=Path, default=ARTIFACTS)
    args = parser.parse_args()
    for category in args.categories:
        fit_category(args.dataset, category, args.models, args.data_root, args.artifacts)
        calibrate(args.dataset, category, args.data_root, args.artifacts)


if __name__ == "__main__":
    main()
