"""Export the ResNet-18 feature extractor to ONNX and prove the export matches PyTorch.

    python -m tools.fit_backbone

Needs the packages in tools/requirements-fit.txt. The weights are the original torchvision ResNet-18 ImageNet
weights, taken from the timm copy that stores them as safetensors, so no pickled file is ever loaded.
"""
import argparse
import json
import platform
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
from safetensors.torch import load_file
from torch import nn
from torchvision.models import ResNet, resnet18

from backend.inspection.common import ROOT, digest, json_bytes
from backend.inspection.detection.backbone import preprocess

from .data.net import download, sha256_file

WEIGHTS_URL = ("https://huggingface.co/timm/resnet18.tv_in1k/resolve/"
               "bbd144b3e5565108aad885f145491d11bc6ce807/model.safetensors")
WEIGHTS_SHA256 = "694f673df6520a3158624e8a89af086f59923ee4cd7436fe5bc3bc71d295ad81"
ARTIFACTS = ROOT / "artifacts"
ONNX_NAME = "backbone-resnet18-tv-in1k.onnx"
INPUT_SIZE = 256
OPSET = 17


class Features(nn.Module):
    """ResNet-18 up to layer3, returning the outputs of layers 1, 2 and 3."""

    def __init__(self, network: ResNet):
        super().__init__()
        self.network = network

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        n = self.network
        x = n.maxpool(n.relu(n.bn1(n.conv1(x))))
        first = n.layer1(x)
        second = n.layer2(first)
        return first, second, n.layer3(second)


def build(weights: Path) -> Features:
    network = resnet18(weights=None)
    network.load_state_dict(load_file(weights), strict=True)
    return Features(network).eval()


def golden_check(model: Features, onnx_path: Path, samples: list[np.ndarray]) -> dict:
    model.eval()  # torch.onnx.export restores the wrapper's training flag, which re-enables batch statistics
    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    batch = np.stack([preprocess(sample, INPUT_SIZE) for sample in samples])
    with torch.no_grad():
        expected = [t.numpy() for t in model(torch.from_numpy(batch))]
    actual = session.run(None, {session.get_inputs()[0].name: batch})
    return {"maxAbsDiff": max(float(np.abs(a - e).max()) for a, e in zip(actual, expected, strict=True)),
            "outputs": [list(a.shape) for a in actual], "images": len(samples)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ARTIFACTS)
    parser.add_argument("--tolerance", type=float, default=1e-3)
    args = parser.parse_args()
    weights = ROOT / ".local" / "data" / "downloads" / "resnet18-tv-in1k" / "model.safetensors"
    download(WEIGHTS_URL, weights, WEIGHTS_SHA256, 60_000_000)
    model = build(weights)
    args.out.mkdir(parents=True, exist_ok=True)
    onnx_path = args.out / ONNX_NAME
    dummy = torch.zeros(1, 3, INPUT_SIZE, INPUT_SIZE)
    torch.onnx.export(model, (dummy,), str(onnx_path), input_names=["image"],
                      output_names=["layer1", "layer2", "layer3"],
                      dynamic_axes={"image": {0: "batch"}, "layer1": {0: "batch"}, "layer2": {0: "batch"},
                                    "layer3": {0: "batch"}}, opset_version=OPSET, dynamo=False)
    rng = np.random.default_rng(0)
    samples = [rng.integers(0, 256, (INPUT_SIZE, INPUT_SIZE, 3), dtype=np.uint8) for _ in range(3)]
    check = golden_check(model, onnx_path, samples)
    if check["maxAbsDiff"] > args.tolerance:
        onnx_path.unlink()
        sys.exit(f"ONNX output differs from PyTorch by {check['maxAbsDiff']:.2e} (limit {args.tolerance})")
    record = {
        "schemaVersion": 1, "file": ONNX_NAME, "sha256": digest(onnx_path.read_bytes()), "inputSize": INPUT_SIZE,
        "network": "torchvision resnet18, layers 1-3", "opset": OPSET,
        "weights": {"source": WEIGHTS_URL, "sha256": sha256_file(weights), "license": "BSD-3-Clause (timm card)",
                    "trainedOn": "ImageNet-1k", "note": "Original torchvision weights, stored as safetensors."},
        "goldenCheck": check, "tolerance": args.tolerance,
        "versions": {"python": platform.python_version(), "torch": torch.__version__, "onnxruntime": ort.__version__},
    }
    (args.out / "backbone.json").write_bytes(json_bytes(record))
    print(json.dumps({"sha256": record["sha256"], "goldenCheck": check}, indent=1))


if __name__ == "__main__":
    main()
