# Dataset and model register

Every dataset and pretrained model this project uses, with the terms it comes with. Checked on 2026-12-01 against
the primary sources listed. Nothing here is legal advice. Datasets and fitted model files are not committed to this
repository; the scripts download them and verify SHA-256 hashes.

## Datasets

| | VisA | MVTec AD |
| --- | --- | --- |
| Source | [amazon-science/spot-diff](https://github.com/amazon-science/spot-diff) | [mvtec.com/company/research/datasets/mvtec-ad](https://www.mvtec.com/company/research/datasets/mvtec-ad) |
| Owner | Amazon (Zou, Jeong, Pemula, Zhang, Dabeer; ECCV 2022) | MVTec Software GmbH |
| License | CC BY 4.0 ([README](https://github.com/amazon-science/spot-diff#license) and the `LICENSE-DATASET` file inside the archive, byte-identical to the one on GitHub) | CC BY-NC-SA 4.0 (license section of the dataset page; the mirror's `license.txt` is the full legal text) |
| Allowed use | Any purpose, including commercial, with attribution | Non-commercial use only. Adapted material must be shared under the same license |
| Redistribution | Allowed with attribution | Allowed non-commercially under the same license. This project does not redistribute the data |
| Attribution | Zou et al., "SPot-the-Difference Self-Supervised Pre-training for Anomaly Detection and Segmentation", ECCV 2022 | Bergmann, Fauser, Sattlegger, Steger, "A Comprehensive Real-World Dataset for Unsupervised Anomaly Detection", CVPR 2019. Copyright 2019 MVTec Software GmbH |
| Categories used | `pcb1`, `capsules` | `bottle`, `screw`, `metal_nut`, `carpet` |
| Where it comes from here | The official S3 archive `VisA_20220922.tar` (1,929,840,640 bytes, SHA-256 `2eb8690c803ab37de0324772964100169ec8ba1fa3f7e94291c9ca673f40f362`) | A Hugging Face copy, see below |
| Split used | The official `1cls` split inside the archive: normal images for training, a mixed test set | The official split recorded in the copy's metadata: normal images for training, a mixed test set |

### How MVTec AD was obtained

The official download is behind a form that asks for personal details, and its host did not resolve from the
machine used for development. The data was instead taken from
[Voxel51/mvtec-ad](https://huggingface.co/datasets/Voxel51/mvtec-ad) on Hugging Face, pinned to revision
`30a183a3b96e3aef953f230784b123b719b09d97`. That copy carries MVTec's original `readme.txt` and `license.txt` and
declares CC BY-NC-SA 4.0. Its image counts match the official numbers (for example, `bottle` has 209 training
images and 83 test images).

Integrity: `samples.json` is pinned to SHA-256 `dbbbb94c...281d`, `license.txt` to `a355a579...a330`, and every
image and mask is checked against the SHA-256 that Hugging Face records for that revision. This proves the files
are the ones published in that revision. It does not prove they equal MVTec's own archive, which publishes no hashes.
Reading MVTec's official archive layout instead would need a small adapter in `tools/data/prepare.py`; none is included.

### Splits and what each is used for

Training images are the official normal images. The official test images are divided into a validation part (used
to choose thresholds) and a test part (used only for the reported results), by a seeded hash of the image id,
stratified by label and defect type. The lists are frozen in [evidence/data/](../evidence/data/) and were committed
before any model was evaluated.

| Dataset | Category | Train (good) | Validation (good + defect) | Test (good + defect) | Manifest SHA-256 (start) |
| --- | --- | --- | --- | --- | --- |
| MVTec AD | bottle | 209 | 6 + 19 | 14 + 44 | 93dccbd05782 |
| MVTec AD | carpet | 280 | 8 + 27 | 20 + 62 | 8cdecf93df88 |
| MVTec AD | metal_nut | 220 | 7 + 29 | 15 + 64 | 55ca09257480 |
| MVTec AD | screw | 320 | 12 + 36 | 29 + 83 | a723a867cb3d |
| VisA | capsules | 542 | 18 + 29 | 42 + 71 | 73af687249a4 |
| VisA | pcb1 | 904 | 30 + 29 | 70 + 71 | b30955c2f6be |

Neither dataset identifies which photos show the same physical part, so each photo is treated as its own item.
The preparation step checks that no byte-identical image appears in two splits (none does). It cannot rule out two
photos of one part landing in different splits.

Defect type names for VisA come from the class table in `utils/id2class.py` of the spot-diff repository
(Apache-2.0), applied to the multi-class masks. MVTec defect types are the folder names of the official release.

## Pretrained model

| | |
| --- | --- |
| Network | ResNet-18, layers 1 to 3 (a feature extractor, not a classifier) |
| Weights | The original torchvision ResNet-18 ImageNet-1k weights, taken from [timm/resnet18.tv_in1k](https://huggingface.co/timm/resnet18.tv_in1k) revision `bbd144b3e5565108aad885f145491d11bc6ce807` as `model.safetensors` (SHA-256 `694f673df6520a3158624e8a89af086f59923ee4cd7436fe5bc3bc71d295ad81`). A safetensors file holds only arrays, so no pickled file is loaded |
| License | BSD-3-Clause, as stated on the timm model card. The images the weights were trained on (ImageNet-1k) have their own access terms limiting them to non-commercial research and education. Check these before any commercial use |
| Export | `tools/fit_backbone.py` writes an ONNX file and compares it with PyTorch on three random images (largest absolute difference 4.1e-6; the limit is 1e-3). The ONNX file is what the app and the evaluation scripts run |

## Other material

| Item | Source | License | Use |
| --- | --- | --- | --- |
| Synthetic tray photos | Generated by `tools/experiment.py generate` with a fixed seed | This project's MIT license | Test fixture, runs with no download |
| torchvision, PyTorch | pytorch.org | BSD-style | Fitting and export only, not the running app |
| ONNX Runtime | Microsoft | MIT | Runs the network in the app |
| OpenCV | opencv.org | Apache-2.0 | Image decoding, ORB keypoints, homography |

## Derived files

The fitted models in `artifacts/` and the heat maps and failure images produced from MVTec AD are adaptations of
that dataset. They are not committed here. Keep them non-commercial and, if you share them, share them under CC BY-NC-SA
4.0 with the attribution above. Models fitted on VisA are covered by CC BY 4.0 attribution. The public demo mode in
this repository is set up to ship the VisA categories and the synthetic tray only, for this reason.
