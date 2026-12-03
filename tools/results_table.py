"""Turn the evaluation reports in evidence/real into the Markdown results table used by the README.

    python -m tools.results_table                  # print the table
    python -m tools.results_table --update README.md   # rewrite the block between the results markers
"""
import argparse
import json
from pathlib import Path

from backend.inspection.common import ROOT

REPORTS = ROOT / "evidence" / "real"
MARKERS = ("<!-- results:start -->", "<!-- results:end -->")
DATASETS = {"visa": "VisA", "mvtec": "MVTec AD"}
FAMILIES = {"padim": "PaDiM", "patchcore": "PatchCore", "reference": "Reference difference"}
HEADER = ["Part", "Model", "Image AUROC", "Pixel AUROC", "Unscored", "Missed defects", "Good flagged", "Needs review",
          "Median time"]


def _score(value: float | None) -> str:
    return "–" if value is None else f"{value:.3f}"


def _row(report: dict, model: dict) -> str:
    op = model["operatingPoint"]
    part = f"{report['datasetCategory']} ({DATASETS[report['dataset']]})"
    image, pixel = _score(model["imageAuroc"]), _score(model["pixelAuroc"])
    if coverage := model.get("scoreCoverage"):
        image += f" ({coverage['defective']}/{op['defective']} def., {coverage['good']}/{op['good']} good)"
        pixel += f" ({coverage['pixelMasks']}/{op['defective']} masks, {coverage['pixelGood']}/{op['good']} good)"
    unscored = f"{model['unscored']}/{op['total']}" if "unscored" in model else "–"
    cells = [part, FAMILIES[model["family"]], image, pixel, unscored,
             f"{op['falseAccepts']}/{op['defective']}", f"{op['falseRejects']}/{op['good']}",
             f"{op['reviewRequired']}/{op['total']}", f"{model['latency']['p50Ms']:.0f} ms"]
    return "| " + " | ".join(cells) + " |"


def render(reports: list[dict]) -> str:
    lines = ["| " + " | ".join(HEADER) + " |", "| --- | --- |" + " ---: |" * (len(HEADER) - 2)]
    rows = sorted(((report["datasetCategory"], report["dataset"], version, report, model, skipped)
                   for report in reports for model_map, skipped in ((report["models"], False),
                       (report.get("skippedModels", {}), True)) for version, model in model_map.items()),
                  key=lambda item: item[:3])
    for part, dataset, _, report, model, skipped in rows:
        if skipped:
            lines.append(f"| {part} ({DATASETS[dataset]}) | {FAMILIES[model['family']]} | No validation policy |"
                         + " – |" * (len(HEADER) - 3))
        else:
            lines.append(_row(report, model))
    return "\n".join(lines)


def replace_block(text: str, table: str) -> str:
    start, end = MARKERS
    if start not in text or end not in text:
        raise ValueError("The document has no results markers")
    head, rest = text.split(start, 1)
    return head + start + "\n" + table + "\n" + end + rest.split(end, 1)[1]


def load_reports(folder: Path = REPORTS) -> list[dict]:
    return [json.loads(path.read_bytes()) for path in sorted(folder.glob("*.json"))]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--update", type=Path, help="a Markdown file with results markers to rewrite in place")
    args = parser.parse_args()
    table = render(load_reports())
    if args.update is None:
        print(table)
        return
    text = args.update.read_text(encoding="utf-8", newline="")
    args.update.write_text(replace_block(text, table), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
