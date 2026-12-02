# Quality Bench

[![CI](https://github.com/computer-vision-apps/defect-inspection/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/computer-vision-apps/defect-inspection/actions/workflows/ci.yml)

Quality Bench finds defects in photos of manufactured parts: you upload a photo, it shows where the part looks
unusual and suggests pass, review or defect, and you make the final call.

![A circuit board photo, its heat map and the model's finding](docs/images/heat-map.png)

*A VisA circuit-board photo scored by PaDiM. The score 23.73 is above the defect threshold 14.08, so the model suggests
a defect and marks the most unusual region. This is the best-scoring defective photo of that test set. The results
table shows how often the model gets it wrong.*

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

You need Python 3.13 and Node 22.12 or newer. Tested on Windows 11. On macOS or Linux, replace `.venv/Scripts/python`
with `.venv/bin/python`.

```sh
git clone https://github.com/computer-vision-apps/defect-inspection.git && cd defect-inspection
python -m venv .venv
.venv/Scripts/python -m pip install --require-hashes -r backend/requirements.lock.txt
.venv/Scripts/python -m tools.experiment generate     # computer-generated tray photos, no download
npm ci && npm run build
.venv/Scripts/python -m backend.serve                  # then open http://127.0.0.1:8060/
```

That gives you the app and the synthetic tray screens. **Inspect photos** needs fitted models: it says so until you
make some. A public demo is not deployed yet; a link will go here when it is.

### Fit models for real parts

Fitting downloads the VisA photos (1.8 GB) and the ResNet-18 weights, then takes one to six minutes per part and
model on a laptop CPU (PatchCore about 14 minutes). The data commands and the fitting run for the 2026-12-01 results;
a full run from a clean clone has not been repeated since.

```sh
.venv/Scripts/python -m pip install -r tools/requirements-fit.txt --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple
.venv/Scripts/python -m tools.fit_backbone                          # ResNet-18 feature extractor, exported to ONNX
.venv/Scripts/python -m tools.data fetch visa                       # 1.8 GB, hash-checked
.venv/Scripts/python -m tools.data prepare visa pcb1 capsules       # official train and test split, plus a validation split
.venv/Scripts/python -m tools.pipeline visa pcb1 capsules           # fit every model, choose thresholds on validation
.venv/Scripts/python -m tools.evaluate visa pcb1 --cpu "your CPU"   # score the held-out test photos once
```

MVTec AD works the same way (`fetch mvtec bottle screw`) but its licence forbids commercial use. See the
[dataset register](docs/dataset-register.md). Your own photos: [photo protocol](docs/photo-protocol.md).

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

Scored once on photos that were held back, on 1 December 2026. CPU only (AMD Ryzen 7 7840HS, ONNX Runtime 1.32, Python
3.13), one photo at a time. Data: [VisA](https://github.com/amazon-science/spot-diff) (CC BY 4.0) and
[MVTec AD](https://www.mvtec.com/company/research/datasets/mvtec-ad) (CC BY-NC-SA 4.0). Thresholds are the defaults
chosen on separate validation photos. *Missed defects* are defective photos called pass candidates, *good flagged* are
good photos called defect candidates, and *needs review* counts all photos in the review band.

<!-- results:start -->
| Part | Model | Image AUROC | Pixel AUROC | Missed defects | Good flagged | Needs review | Median time |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| bottle (MVTec AD) | PaDiM | 0.995 | 0.982 | 0/44 | 2/14 | 0/58 | 22 ms |
| bottle (MVTec AD) | PatchCore | 1.000 | 0.982 | 0/44 | 0/14 | 0/58 | 94 ms |
| bottle (MVTec AD) | Reference difference | 0.500 | 0.546 | 1/44 | 0/14 | 56/58 | 59 ms |
| capsules (VisA) | PaDiM | 0.616 | 0.924 | 1/71 | 1/42 | 108/113 | 28 ms |
| capsules (VisA) | PatchCore | 0.735 | 0.966 | 3/71 | 4/42 | 67/113 | 105 ms |
| capsules (VisA) | Reference difference | 0.750 | 0.642 | 0/71 | 0/42 | 113/113 | 73 ms |
| carpet (MVTec AD) | PaDiM | 0.965 | 0.988 | 2/62 | 1/20 | 15/82 | 20 ms |
| carpet (MVTec AD) | PatchCore | 0.976 | 0.989 | 4/62 | 1/20 | 0/82 | 97 ms |
| metal_nut (MVTec AD) | PaDiM | 0.978 | 0.973 | 0/64 | 1/15 | 11/79 | 21 ms |
| metal_nut (MVTec AD) | PatchCore | 1.000 | 0.984 | 0/64 | 1/15 | 2/79 | 95 ms |
| pcb1 (VisA) | PaDiM | 0.867 | 0.989 | 7/71 | 10/70 | 31/141 | 27 ms |
| pcb1 (VisA) | PatchCore | 0.916 | 0.996 | 2/71 | 6/70 | 32/141 | 106 ms |
| pcb1 (VisA) | Reference difference | 0.844 | 0.826 | 1/71 | 13/70 | 45/141 | 40 ms |
| screw (MVTec AD) | PaDiM | 0.739 | 0.976 | 1/83 | 13/29 | 32/112 | 21 ms |
| screw (MVTec AD) | PatchCore | 0.961 | 0.991 | 1/83 | 5/29 | 10/112 | 95 ms |
| screw (MVTec AD) | Reference difference | 0.621 | 0.706 | 3/83 | 9/29 | 62/112 | 39 ms |
<!-- results:end -->

AUROC is the chance that a random defective photo scores higher than a random good one (0.5 is chance, 1.0 is
perfect). Full per-part reports, with recall for each defect type, are in [`evidence/real/`](evidence/real/) and on the
**Results** screen. Results on the computer-generated trays are separate and are not real-world accuracy:
[synthetic tray notes](docs/synthetic-tray.md).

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
- Not done: a public demo is not deployed (the container was built and run locally, but not behind HTTPS), a
  screen-reader pass has not been made, and fitting from your own photo folders is not implemented yet.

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
.venv/Scripts/python -m ruff check . && .venv/Scripts/python -m mypy
.venv/Scripts/python -m pytest --cov            # API and detector tests, no downloads needed
npm run typecheck && npm run lint && npm run build
npm run test:e2e                                 # Chromium or Edge; starts its own server on port 18060
.venv/Scripts/python -m pytest -m exercise exercises   # your turn: these fail until you write the code
```

CI runs the same checks on every pull request. There are no releases yet.

## Documentation

[User guide](docs/user-guide.md) · [Architecture](docs/architecture.md) · [Learning guide](docs/learning.md) ·
[Exercises](exercises/README.md) · [Deploying the demo](docs/deploy.md) · [Dataset register](docs/dataset-register.md)

## License and credits

The code is MIT licensed ([LICENSE](LICENSE)). The photos and the fitted models keep their own licences.

- **VisA**: Zou, Jeong, Pemula, Zhang, Dabeer, "SPot-the-Difference Self-Supervised Pre-training for Anomaly
  Detection and Segmentation", ECCV 2022. CC BY 4.0. The screenshots use VisA photos.
- **MVTec AD**: Bergmann, Fauser, Sattlegger, Steger, "A Comprehensive Real-World Dataset for Unsupervised Anomaly
  Detection", CVPR 2019. Copyright MVTec Software GmbH, CC BY-NC-SA 4.0. Models fitted on it are for non-commercial
  use and are not committed or served by the public demo.
- **ResNet-18 weights**: torchvision's ImageNet-1k weights, taken from [timm/resnet18.tv_in1k](https://huggingface.co/timm/resnet18.tv_in1k)
  (BSD-3-Clause). The ImageNet photos they were trained on have their own terms.
- **Libraries**: OpenCV (Apache-2.0), ONNX Runtime (MIT), FastAPI and Uvicorn (MIT and BSD), NumPy (BSD), React and
  Vite (MIT), Playwright (Apache-2.0). PaDiM follows Defard et al. 2020 and PatchCore follows Roth et al. 2022.
