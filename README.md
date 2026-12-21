# Quality Bench

[![CI for main](https://github.com/computer-vision-apps/defect-inspection/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/computer-vision-apps/defect-inspection/actions?query=branch%3Amain)

Quality Bench helps you inspect photos of manufactured parts. It highlights unusual regions, suggests pass, review
or defect, and lets you record the final call.

![A circuit board photo, its heat map and the model's finding](docs/images/heat-map.png)

*PaDiM flagged this VisA circuit board at 23.73. See the [recorded miss and false alarm](docs/user-guide.md#10-play-back-real-photos)
alongside it.*

## What you can do

- Upload PNG or JPEG photos, or pick sample photos from a public dataset, and inspect them as a batch.
- See a score, a heat map and the most unusual region for each photo, with a plain-language reading of the score.
- Choose between three models: PaDiM, PatchCore, and a reference-difference model that lines the photo up first.
- Move the two thresholds on held-out validation photos, see the missed defects, false alarms and review load change
  live, and save the result as a new numbered version.
- Record Accept, Reject or Hold with a reason. Every change is kept as a new version of the decision.
- Compare models on photos that were set aside until the end, with counts and their denominators.
- Run the whole thing on your own computer: photos are never sent anywhere.

## Quick start

You need Python 3.13 and Node 22.12 or newer. The clone uses published main. The optional pin reproduces the published review baseline.
On Linux or macOS, replace `.venv/Scripts/python` with `.venv/bin/python`.

```sh
git clone --branch main https://github.com/computer-vision-apps/defect-inspection.git
cd defect-inspection
# Optional baseline: git switch --detach 79daf6370e3a155a0bb51bf411121e25466a5ce5
python -m venv .venv
.venv/Scripts/python -m pip install --require-hashes -r backend/requirements.lock.txt
.venv/Scripts/python -m tools.experiment generate     # computer-generated tray photos, no download
npm ci
npm run build
.venv/Scripts/python -m backend.serve                  # then open http://127.0.0.1:8060/
```

If you already have the repository checked out, start at `python -m venv .venv`. Open **Inspect photos → Inspect sample**
for three saved VisA cases with scores and heat maps. When the workspace has no usable model, the examples open
automatically. To inspect new photos, [fit or restore and verify a model](docs/user-guide.md#fit-a-model-for-live-inspection),
restart the local server, then choose **Reload workspace**. The photo workspace enables **Inspect** when
the selected model's threshold version and both values are visible. If the list is empty or cannot be loaded,
choose **Retry thresholds**. Your uploaded photos and selections are kept while you retry. If workspace settings
cannot be verified, use **Reconnect**. The recorded circuit-board cases remain available.

## How it works

```mermaid
flowchart LR
    P[Photo] --> M[Pretrained ResNet-18<br/>patch features]
    M --> S[PaDiM or PatchCore<br/>compare with good parts]
    S --> H[Heat map and one score]
    H --> T{Two thresholds}
    T -->|below low| A[Pass candidate]
    T -->|between| R[Review required]
    T -->|from high| D[Defect candidate]
    A & R & D --> U[Your decision, with a reason]
```

The models learn only from photos of good parts. A pretrained network describes every patch of a photo with numbers,
and PaDiM or PatchCore measures how far each patch is from what that spot looks like on good parts. The largest
distance is the photo's score. Two thresholds, chosen on separate validation photos, turn the score into pass, review
or defect. A person always decides. See the [architecture](docs/architecture.md) and the
[learning guide](docs/learning.md).

## Results

Frozen test photos from [VisA](https://github.com/amazon-science/spot-diff) and
[MVTec AD](https://www.mvtec.com/research-teaching/datasets/mvtec-ad). Scores and counts were replayed on 3 December
2026 with unchanged artifacts and thresholds. Median times cover detector inference, excluding file reads and API
work. They come from the 1 December run on an AMD Ryzen 7 7840HS (Windows 11, Python 3.13, ONNX Runtime 1.32 with
default threads, one photo at a time).

<!-- results:start -->
| Part | Model | Image AUROC | Pixel AUROC | Unscored | Missed defects | Good flagged | Needs review | Median time |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| bottle (MVTec AD) | PaDiM | 0.995 (44/44 def., 14/14 good) | 0.982 (44/44 masks, 14/14 good) | 0/58 | 0/44 | 2/14 | 0/58 | 22 ms |
| bottle (MVTec AD) | PatchCore | 1.000 (44/44 def., 14/14 good) | 0.982 (44/44 masks, 14/14 good) | 0/58 | 0/44 | 0/14 | 0/58 | 94 ms |
| bottle (MVTec AD) | Reference difference | 0.500 (4/44 def., 2/14 good) | 0.505 (4/44 masks, 2/14 good) | 52/58 | 1/44 | 0/14 | 56/58 | 59 ms |
| capsules (VisA) | PaDiM | 0.616 (71/71 def., 42/42 good) | 0.924 (71/71 masks, 42/42 good) | 0/113 | 1/71 | 1/42 | 108/113 | 28 ms |
| capsules (VisA) | PatchCore | 0.735 (71/71 def., 42/42 good) | 0.966 (71/71 masks, 42/42 good) | 0/113 | 3/71 | 4/42 | 67/113 | 105 ms |
| capsules (VisA) | Reference difference | 0.750 (2/71 def., 2/42 good) | 0.670 (2/71 masks, 2/42 good) | 109/113 | 0/71 | 0/42 | 113/113 | 73 ms |
| carpet (MVTec AD) | PaDiM | 0.965 (62/62 def., 20/20 good) | 0.988 (62/62 masks, 20/20 good) | 0/82 | 2/62 | 1/20 | 15/82 | 20 ms |
| carpet (MVTec AD) | PatchCore | 0.976 (62/62 def., 20/20 good) | 0.989 (62/62 masks, 20/20 good) | 0/82 | 4/62 | 1/20 | 0/82 | 97 ms |
| carpet (MVTec AD) | Reference difference | No validation policy | – | – | – | – | – | – |
| metal_nut (MVTec AD) | PaDiM | 0.978 (64/64 def., 15/15 good) | 0.973 (64/64 masks, 15/15 good) | 0/79 | 0/64 | 1/15 | 11/79 | 21 ms |
| metal_nut (MVTec AD) | PatchCore | 1.000 (64/64 def., 15/15 good) | 0.984 (64/64 masks, 15/15 good) | 0/79 | 0/64 | 1/15 | 2/79 | 95 ms |
| metal_nut (MVTec AD) | Reference difference | No validation policy | – | – | – | – | – | – |
| pcb1 (VisA) | PaDiM | 0.867 (71/71 def., 70/70 good) | 0.989 (71/71 masks, 70/70 good) | 0/141 | 7/71 | 10/70 | 31/141 | 27 ms |
| pcb1 (VisA) | PatchCore | 0.916 (71/71 def., 70/70 good) | 0.996 (71/71 masks, 70/70 good) | 0/141 | 2/71 | 6/70 | 32/141 | 106 ms |
| pcb1 (VisA) | Reference difference | 0.844 (71/71 def., 70/70 good) | 0.926 (71/71 masks, 70/70 good) | 0/141 | 1/71 | 13/70 | 45/141 | 40 ms |
| screw (MVTec AD) | PaDiM | 0.739 (83/83 def., 29/29 good) | 0.976 (83/83 masks, 29/29 good) | 0/112 | 1/83 | 13/29 | 32/112 | 21 ms |
| screw (MVTec AD) | PatchCore | 0.961 (83/83 def., 29/29 good) | 0.991 (83/83 masks, 29/29 good) | 0/112 | 1/83 | 5/29 | 10/112 | 95 ms |
| screw (MVTec AD) | Reference difference | 0.621 (44/83 def., 18/29 good) | 0.901 (44/83 masks, 18/29 good) | 50/112 | 3/83 | 9/29 | 62/112 | 39 ms |
<!-- results:end -->

Image AUROC ranks scored photos. Pixel AUROC compares heat maps against annotated defect masks and good-photo
backgrounds. For the reference model, the evaluator aligns the mask and heat map and compares their valid overlap.
Unscored photos count toward **Needs review**. The capsules reference ranks four scored photos at 0.750 and sends all
113 photos to review. A dash marks an unmeasured value. The
[full reports](evidence/real/) include per-defect counts and thresholds. See also the [synthetic tray results](docs/synthetic-tray.md).

## Limitations

- Each model knows one kind of part. A model fitted on bottles cannot judge screws.
- The datasets are tidy: fixed cameras, steady light, centred parts. These results do not predict a factory floor.
- Test sets are small (14 to 83 photos per class), so one photo moves a rate by 1 to 7 points.
- Thresholds were tuned on 6 to 30 good validation photos. Some are extreme: `bottle` has no review band, while
  `capsules` sends 108 of 113 photos to review with PaDiM and 67 with PatchCore.
- PaDiM is weak on `screw` (image AUROC 0.739) and `capsules` (0.616). PatchCore does much better on `screw` (0.961) but
  takes about four times as long per photo, and is still only 0.735 on `capsules`. The reference model needs a part that
  sits the same way every time, and cannot align `metal_nut`, `carpet` or most `capsules` photos at all.
- Speed was measured on one laptop. Nothing was measured on a server or a GPU, and there are no field measurements.
- It is a decision aid, not a certified inspection system.
- Public HTTPS, physical-device accessibility and screen-reader use are untested. Fitting from private photo folders
  is unavailable. You can inspect your own photos with an existing compatible model.

## Project layout

```text
backend/        FastAPI service: boundary, routes, store, worker, detectors (inspection/detection/)
web/            React app, one file per screen; text lives in public/defect-inspection.model.json
tools/          data download and split, fitting, calibration, evaluation, screenshots
tests/          API, detector and browser tests (Playwright in tests/browser)
exercises/      coding exercises for learners, with tests but no solutions
evidence/       held-out reports (real/) and the synthetic tray results
docs/           user guide, architecture, learning guide, dataset register, deployment
```

## Development and tests

```sh
.venv/Scripts/python -m pip install --require-hashes -r backend/requirements-dev.lock.txt
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m mypy
.venv/Scripts/python -m pytest --cov --cov-fail-under=65
npm run typecheck
npm run lint
npm run build
npm run test:e2e                                 # Chromium or Edge; starts its own server on port 18060
.venv/Scripts/python -m pytest -m exercise exercises   # your turn: these fail until you write the code
```

The workflow runs Python, web and Chromium checks on pull requests and pushes to `main` or `v3/fixes`.
The branch badge shows a result after the first hosted run. There are no releases or hosted demo yet.

## Documentation

[User guide](docs/user-guide.md) · [Architecture](docs/architecture.md) · [Learning guide](docs/learning.md) ·
[Exercises](exercises/README.md) · [Deploying the demo](docs/deploy.md) · [Dataset register](docs/dataset-register.md)

## License and credits

The code is MIT licensed ([LICENSE](LICENSE)). The photos and the fitted models keep their own licences.

- **VisA**: Zou, Jeong, Pemula, Zhang, Dabeer, "SPot-the-Difference Self-Supervised Pre-training for Anomaly
  Detection and Segmentation", ECCV 2022. The screenshots and playback resize and overlay these photos.
  [Source](https://github.com/amazon-science/spot-diff#license) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
- **MVTec AD**: Bergmann, Fauser, Sattlegger, Steger, "A Comprehensive Real-World Dataset for Unsupervised Anomaly
  Detection", CVPR 2019. Copyright MVTec Software GmbH, CC BY-NC-SA 4.0. Models fitted on it are for non-commercial
  use and are not committed or served by the public demo.
- **ResNet-18 weights**: torchvision's ImageNet-1k weights, taken from [timm/resnet18.tv_in1k](https://huggingface.co/timm/resnet18.tv_in1k)
  (BSD-3-Clause). The ImageNet photos they were trained on have their own terms.
- **Libraries**: OpenCV (Apache-2.0), ONNX Runtime (MIT), FastAPI and Uvicorn (MIT and BSD), NumPy (BSD), React and
  Vite (MIT), Playwright (Apache-2.0). PaDiM follows Defard et al. 2020 and PatchCore follows Roth et al. 2022.
