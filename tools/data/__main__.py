"""Command line: fetch and prepare the real datasets.

    python -m tools.data fetch visa
    python -m tools.data fetch mvtec bottle screw metal_nut carpet
    python -m tools.data prepare visa pcb1 capsules
    python -m tools.data prepare mvtec bottle screw metal_nut carpet
"""
import argparse
from pathlib import Path

from backend.inspection.common import ROOT

from .fetch import fetch_mvtec, fetch_visa
from .prepare import prepare
from .sources import DATA_ROOT, MVTEC, VISA


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("fetch", "prepare"))
    parser.add_argument("dataset", choices=("visa", "mvtec"))
    parser.add_argument("categories", nargs="*")
    parser.add_argument("--root", type=Path, default=ROOT / DATA_ROOT)
    args = parser.parse_args()
    known = VISA.categories if args.dataset == "visa" else MVTEC.categories
    chosen = tuple(args.categories) or known
    if unknown := [name for name in chosen if name not in known]:
        parser.error(f"unsupported categories for {args.dataset}: {unknown}; choose from {known}")
    if args.action == "fetch":
        path = fetch_visa(args.root) if args.dataset == "visa" else fetch_mvtec(args.root, chosen)
        print(f"{args.dataset}: verified download at {path}")
        return
    tar = fetch_visa(args.root) if args.dataset == "visa" else None
    for category in chosen:
        manifest = prepare(args.dataset, category, args.root, tar)
        print(f"{args.dataset}/{category}: {len(manifest['items'])} images {manifest['counts']} "
              f"manifest {manifest['manifestSha256'][:16]} audit {manifest['audit']}")


if __name__ == "__main__":
    main()
