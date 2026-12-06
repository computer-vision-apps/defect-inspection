"""Detector maths checked against direct definitions, with a small deterministic stand-in for the network."""
import io
import zipfile

import cv2 as cv
import numpy as np
import pytest

from backend.inspection.common import digest
from backend.inspection.detection import ALIGNMENT_FAILED
from backend.inspection.detection import maps as mp
from backend.inspection.detection.artifacts import load_arrays, save_arrays
from backend.inspection.detection.backbone import preprocess
from backend.inspection.detection.detectors import FeatureConfig, FeatureDetector, golden_to_arrays, load_detector
from backend.inspection.detection.embedding import box3, padim_embedding, patchcore_embedding, to_grid
from backend.inspection.detection.padim import PadimAccumulator, choose_channels, padim_map
from backend.inspection.detection.patchcore import PatchCore, greedy_coreset, patchcore_map
from backend.inspection.detection.reference import Golden, ReferenceDetector, make_golden


class StubBackbone:
    """Three feature maps from fixed random 1x1 convolutions of the (pooled) image: local colour, no training."""

    def __init__(self, seed: int = 0):
        rng = np.random.default_rng(seed)
        self.weights = [rng.normal(size=(c, 3)).astype(np.float32) for c in (64, 128, 256)]

    def features(self, batch: np.ndarray) -> list[np.ndarray]:
        out = []
        for stride, w in zip((4, 8, 16), self.weights, strict=True):
            pooled = to_grid(batch, batch.shape[2] // stride)
            out.append(np.maximum(np.einsum("oc,nchw->nohw", w, pooled), 0).astype(np.float32))
        return out


def normal_photo(rng: np.random.Generator, size: int = 256) -> np.ndarray:
    ramp = np.linspace(90, 150, size, dtype=np.float32)[None, :, None] * np.ones((size, 1, 3), np.float32)
    return np.clip(ramp + rng.normal(0, 3, (size, size, 3)), 0, 255).astype(np.uint8)


def with_spot(image: np.ndarray) -> np.ndarray:
    spotted = image.copy()
    spotted[100:140, 150:190] = (30, 30, 230)  # a red patch, BGR
    return spotted


def test_to_grid_pools_and_repeats():
    x = np.arange(16, dtype=np.float32).reshape(1, 1, 4, 4)
    assert to_grid(x, 2)[0, 0].tolist() == [[2.5, 4.5], [10.5, 12.5]]
    assert to_grid(x[:, :, :2, :2], 4).shape == (1, 1, 4, 4)
    assert to_grid(x, 4) is x
    with pytest.raises(ValueError):
        to_grid(x, 3)


def test_box3_is_a_zero_padded_neighbourhood_mean():
    x = np.ones((1, 1, 3, 3), np.float32)
    out = box3(x)[0, 0]
    assert out[1, 1] == pytest.approx(1.0)
    assert out[0, 0] == pytest.approx(4 / 9)
    assert out[0, 1] == pytest.approx(6 / 9)


def test_embeddings_have_one_vector_per_patch():
    features = StubBackbone().features(np.zeros((2, 3, 256, 256), np.float32))
    assert padim_embedding(features, 32).shape == (2, 1024, 64 + 128 + 256)
    assert patchcore_embedding(features, 32).shape == (2, 1024, 128 + 256)


def test_padim_matches_numpy_covariance_and_mahalanobis():
    rng = np.random.default_rng(1)
    data = rng.normal(size=(200, 4, 3)) @ np.diag([1.0, 2.0, 0.5]) + 5  # (N, P=4 positions, D=3)
    accumulator = PadimAccumulator(4, 3)
    for part in np.array_split(data, 7):
        accumulator.update(part)
    model = accumulator.finish(np.arange(3), grid=2, epsilon=0.0)
    for p in range(4):
        expected = np.linalg.inv(np.cov(data[:, p, :].T))
        assert model.precision[p] == pytest.approx(expected, rel=1e-3, abs=1e-4)
    query = data[0] + np.array([0.0, 4.0, 0.0])
    scores = padim_map(model, query)
    direct = [np.sqrt((query[p] - model.mean[p]) @ model.precision[p] @ (query[p] - model.mean[p])) for p in range(4)]
    assert scores.ravel() == pytest.approx(direct, rel=1e-4)
    assert padim_map(model, model.mean).max() == pytest.approx(0, abs=1e-3)


def test_padim_needs_two_images_and_channel_choice_is_seeded():
    with pytest.raises(ValueError):
        PadimAccumulator(1, 2).finish(np.arange(2), 1)
    assert choose_channels(448, 100, 7).tolist() == choose_channels(448, 100, 7).tolist()
    assert choose_channels(448, 100, 7).tolist() != choose_channels(448, 100, 8).tolist()
    assert len(set(choose_channels(448, 100, 7).tolist())) == 100


def test_greedy_coreset_covers_outliers_and_is_deterministic():
    rng = np.random.default_rng(2)
    cloud = rng.normal(size=(500, 16)).astype(np.float32)
    cloud[123] += 25  # a far-away patch must be selected early
    chosen = greedy_coreset(cloud, 20, seed=0, project=16)
    assert 123 in chosen.tolist()
    assert len(set(chosen.tolist())) == 20
    assert greedy_coreset(cloud, 20, seed=0, project=16).tolist() == chosen.tolist()
    assert sorted(greedy_coreset(cloud, 500, seed=0, project=16).tolist()) == list(range(500))
    with pytest.raises(ValueError):
        greedy_coreset(cloud, 0, seed=0)


def test_coreset_covers_better_than_a_random_subset():
    rng = np.random.default_rng(4)
    cloud = rng.normal(size=(800, 8)).astype(np.float32)

    def radius(indices: np.ndarray) -> float:
        d = np.linalg.norm(cloud[:, None] - cloud[indices][None], axis=2).min(axis=1)
        return float(d.max())
    assert radius(greedy_coreset(cloud, 40, seed=1, project=8)) < radius(rng.choice(800, 40, replace=False))


def test_patchcore_map_is_the_nearest_neighbour_distance():
    rng = np.random.default_rng(5)
    bank = rng.normal(size=(50, 6)).astype(np.float32)
    query = rng.normal(size=(16, 6)).astype(np.float32)
    expected = np.linalg.norm(query[:, None] - bank[None], axis=2).min(axis=1)
    result = patchcore_map(PatchCore(bank, 4), query)
    assert result.shape == (4, 4)
    assert result.ravel() == pytest.approx(expected, abs=1e-4)
    assert patchcore_map(PatchCore(bank, 4), bank[:16]).max() == pytest.approx(0, abs=1e-3)


@pytest.mark.parametrize("family", ["padim", "patchcore"])
def test_feature_detectors_flag_and_locate_an_unusual_patch(family):
    rng = np.random.default_rng(6)
    backbone = StubBackbone()
    train = [normal_photo(rng) for _ in range(24)]
    config = FeatureConfig(256, 32, 4.0)
    model = _fit_padim(backbone, train) if family == "padim" else _fit_patchcore(backbone, train)
    detector = FeatureDetector(family, backbone, model, config)  # type: ignore[arg-type]
    clean = detector.infer(normal_photo(rng))
    flawed = detector.infer(with_spot(normal_photo(rng)))
    assert flawed.score > 2 * clean.score
    x, y, w, h = mp.top_box(flawed.anomaly_map)
    assert 120 <= x + w / 2 <= 220 and 70 <= y + h / 2 <= 170  # centred near the red patch at x150-190, y100-140
    assert flawed.anomaly_map.shape == flawed.base.shape[:2]


def _fit_padim(backbone: StubBackbone, photos: list[np.ndarray]):
    channels = choose_channels(448, 64, 0)
    accumulator = PadimAccumulator(1024, len(channels))
    batch = np.stack([preprocess(p, 256) for p in photos])
    accumulator.update(padim_embedding(backbone.features(batch), 32)[:, :, channels])
    return accumulator.finish(channels, 32)


def _fit_patchcore(backbone: StubBackbone, photos: list[np.ndarray]) -> PatchCore:
    batch = np.stack([preprocess(p, 256) for p in photos])
    patches = patchcore_embedding(backbone.features(batch), 32).reshape(-1, 384)
    return PatchCore(patches[greedy_coreset(patches, 1500, seed=0)], 32)


def test_artifacts_round_trip_are_deterministic_and_reject_tampering(tmp_path):
    arrays = {"bank": np.arange(12, dtype=np.float32).reshape(3, 4), "ids": np.arange(3, dtype=np.int32)}
    first = save_arrays(tmp_path / "a.npz", arrays, {"grid": 32})
    second = save_arrays(tmp_path / "b.npz", arrays, {"grid": 32})
    assert first == second
    loaded, config = load_arrays(tmp_path / "a.npz", first)
    assert config == {"grid": 32}
    assert loaded["bank"].tolist() == arrays["bank"].tolist()
    with pytest.raises(ValueError, match="SHA-256"):
        load_arrays(tmp_path / "a.npz", "0" * 64)
    raw = bytearray((tmp_path / "a.npz").read_bytes())
    raw[200] ^= 1
    (tmp_path / "t.npz").write_bytes(bytes(raw))
    with pytest.raises(ValueError, match="SHA-256"):
        load_arrays(tmp_path / "t.npz", first)


def test_artifact_loader_refuses_pickled_objects(tmp_path):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive, archive.open("config.npy", "w") as stream:
        np.lib.format.write_array(stream, np.array([{"x": 1}], dtype=object), allow_pickle=True)
    path = tmp_path / "evil.npz"
    path.write_bytes(buffer.getvalue())
    with pytest.raises(ValueError, match="Object arrays"):
        load_arrays(path, digest(path.read_bytes()))


def test_preprocess_shape_range_and_input_checks():
    image = np.full((100, 60, 3), 255, np.uint8)
    out = preprocess(image, 32)
    assert out.shape == (3, 32, 32) and out.dtype == np.float32
    assert out[0, 0, 0] == pytest.approx((1 - 0.485) / 0.229)
    with pytest.raises(ValueError):
        preprocess(np.zeros((10, 10), np.uint8), 32)


def textured(size: tuple[int, int] = (480, 640), seed: int = 11) -> np.ndarray:
    rng = np.random.default_rng(seed)
    image = np.full((*size, 3), 120, np.uint8)
    for _ in range(160):
        x, y = int(rng.integers(0, size[1])), int(rng.integers(0, size[0]))
        cv.circle(image, (x, y), int(rng.integers(3, 14)), tuple(int(v) for v in rng.integers(20, 235, 3)), -1)
    return image


def shifted(image: np.ndarray, angle: float, move: tuple[float, float], gain: float, bias: float) -> np.ndarray:
    h, w = image.shape[:2]
    matrix = cv.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    matrix[:, 2] += move
    warped = cv.warpAffine(image, matrix, (w, h), borderMode=cv.BORDER_REFLECT)
    return np.clip(warped.astype(np.float32) * gain + bias, 0, 255).astype(np.uint8)


def test_reference_model_aligns_a_moved_brighter_photo_and_finds_a_scratch():
    golden = textured()
    detector = ReferenceDetector(make_golden(golden))
    clean = detector.infer(shifted(golden, 4, (12, -9), 1.15, -10))
    assert clean.alignment is not None and clean.alignment.status == "ok" and clean.alignment.inliers >= 15
    damaged = shifted(golden, 4, (12, -9), 1.15, -10)
    cv.rectangle(damaged, (300, 200), (360, 240), (0, 0, 0), -1)
    flawed = detector.infer(damaged)
    assert flawed.score is not None and clean.score is not None
    assert flawed.score > 2 * clean.score
    x, y, w, h = mp.top_box(flawed.anomaly_map)
    assert x < 400 and x + w > 280 and y < 300 and y + h > 150  # the hot region contains the missing patch


def test_reference_model_reports_alignment_failure_instead_of_a_score():
    detector = ReferenceDetector(make_golden(textured()))
    result = detector.infer(np.full((480, 640, 3), 128, np.uint8))
    assert result.score is None and result.anomaly_map is None
    assert result.reason == ALIGNMENT_FAILED
    assert result.alignment is not None and result.alignment.status == "failed"
    unrelated = detector.infer(textured(seed=99))  # a different surface entirely
    assert unrelated.reason == ALIGNMENT_FAILED


def test_golden_survives_the_artifact_round_trip(tmp_path):
    golden = make_golden(textured())
    digest = save_arrays(tmp_path / "ref.npz", golden_to_arrays(golden), {})
    detector = load_detector(tmp_path / "ref.npz", digest, "reference", None)
    assert isinstance(detector, ReferenceDetector)
    assert isinstance(detector.golden, Golden)
    assert np.array_equal(detector.golden.image, golden.image)
    assert np.array_equal(detector.golden.descriptors, golden.descriptors)


def test_overlay_leaves_good_parts_untouched_and_colours_hot_regions():
    base = np.full((40, 40, 3), 100, np.uint8)
    quiet = np.zeros((40, 40), np.float32)
    assert np.array_equal(mp.overlay(base, quiet, low=1.0, high=2.0), base)
    hot = quiet.copy()
    hot[10:20, 10:20] = 5.0
    coloured = mp.overlay(base, hot, low=1.0, high=2.0, box=mp.top_box(hot))
    assert not np.array_equal(coloured[15, 15], base[15, 15])
    assert np.array_equal(coloured[35, 35], base[35, 35])
    assert mp.top_box(quiet) is None
    assert mp.top_box(hot) == (10, 10, 10, 10)


def test_display_size_keeps_aspect_and_never_upscales():
    assert mp.display_size(1070, 1404) == (488, 640)
    assert mp.display_size(100, 200) == (100, 200)
