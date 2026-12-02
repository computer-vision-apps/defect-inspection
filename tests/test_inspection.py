"""Numerical contracts and durable failure/retry checks on isolated SQLite databases."""
import json
import shutil
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import cv2 as cv
import numpy as np

from backend.app import worker_lock
from backend.inspection.common import ROOT, digest
from backend.inspection.metrics import localization, objects, tally
from backend.inspection.store import MAX_ACTIVE, Denied, Store
from backend.inspection.synthetic.models import EVIDENCE, load_models
from backend.inspection.synthetic.pipeline import ReferenceDifference, observe, predict
from backend.inspection.synthetic.tray import DEMO_IDS, load_dataset, read_photo
from backend.inspection.vision import DEFECT, PASS, REVIEW, classify
from backend.inspection.worker import Worker, inspect


class VisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cv.setNumThreads(1)
        cls.assets, cls.hash = load_dataset()
        cls.models, cls.spec = load_models(cls.hash)

    def test_partitions_and_fixture_integrity(self):
        assets = list(self.assets.values())
        self.assertEqual(len(assets), 192)
        self.assertEqual(len({a["sha256"] for a in assets}), 192)
        for key in ("objectId", "batch"):
            groups = {}
            for row in assets:
                groups.setdefault(row[key], set()).add(row["split"])
            self.assertTrue(all(len(splits) == 1 for splits in groups.values()))
        self.assertEqual({a["batch"] for a in assets if a["split"] == "test"}, {"B07", "B08"})
        for asset in assets:
            self.assertEqual(read_photo(asset).shape, (224, 320, 3))

    def test_golden_baseline_on_pattern_and_missing_insert(self):
        cases = [predict(observe(read_photo(self.assets[key])), ReferenceDifference(), (.075, .10)) for key in DEMO_IDS]
        self.assertEqual([f["candidate"] for f in cases], [DEFECT, DEFECT])
        self.assertEqual([f["topRegion"] for f in cases], ["SW", "SE"])
        self.assertAlmostEqual(cases[0]["score"], .2112941, places=5)
        self.assertAlmostEqual(cases[1]["score"], .7411765, places=5)
        rows = [{**out, "label": self.assets[key]["label"]} for key, out in zip(DEMO_IDS, cases, strict=True)]
        self.assertEqual((tally(rows)["falseAccepts"], tally(rows)["falseRejects"]), (0, 1))

    def test_frozen_models_and_alignment_failure(self):
        scores = []
        for model in self.models.values():
            found = [inspect(self.assets[key], model)[1] for key in DEMO_IDS]
            self.assertLess(found[0]["score"], found[1]["score"])
            self.assertEqual(found[1]["candidate"], DEFECT)
            self.assertEqual(found[1]["topRegion"], "SE")
            self.assertEqual(found[1]["regions"][3]["box"], (174, 121, 75, 42))
            scores.append(found[0]["candidate"])
        self.assertEqual(scores, [REVIEW, REVIEW])
        obs = observe(np.zeros((224, 320, 3), dtype=np.uint8))
        self.assertEqual(predict(obs, ReferenceDifference(), (.1, .2))["candidate"], REVIEW)
        self.assertEqual(obs.reason, "alignment_unavailable")

    def test_corrupt_and_oversized_are_refused_before_decode(self):
        asset = self.assets[DEMO_IDS[0]]
        with tempfile.TemporaryDirectory(dir=ROOT / ".local") as temp:
            target = Path(temp) / f"{asset['id']}.png"
            target.write_bytes(b"not a PNG")
            with self.assertRaisesRegex(ValueError, "integrity"):
                read_photo(asset, target.parent)
            with self.assertRaisesRegex(ValueError, "dimensions"):
                read_photo({**asset, "sha256": digest(target.read_bytes())}, target.parent)
            target.write_bytes(b"a" * 262_145)
            with self.assertRaisesRegex(ValueError, "integrity"):
                read_photo(asset, target.parent)

    def test_threshold_edges_and_denominators(self):
        self.assertEqual([classify(score, .1, .2) for score in (None, .05, .1, .19, .2, 1)],
                         [REVIEW, PASS, REVIEW, REVIEW, DEFECT, DEFECT])
        rows = [{"label": label, "candidate": candidate, "objectId": key}
                for label, candidate, key in (
                    ("acceptable", DEFECT, "one"), ("acceptable", REVIEW, "one"),
                    ("missing_insert", PASS, "two"), ("surface_damage", REVIEW, "three"),
                )]
        stats = tally(rows)
        self.assertEqual((stats["falseAccepts"], stats["falseRejects"], stats["reviewRequired"]), (1, 1, 2))
        self.assertEqual((stats["falseAcceptRate"], stats["falseRejectRate"], stats["reviewRate"]), (.5, .5, .5))
        self.assertEqual(tally(objects(rows))["reviewRequired"], 1)
        self.assertIsNone(tally([])["precision"])
        cases = [{"box": [0, 0, 10, 10], "predictedBox": [5, 0, 10, 10]},
                 {"box": [0, 0, 10, 10], "predictedBox": None}]
        self.assertAlmostEqual(localization(cases)["meanIouIncludingMisses"], 1/6)

    def test_artifact_validation(self):
        with tempfile.TemporaryDirectory(dir=ROOT / ".local") as temp:
            path = Path(temp) / "model.json"
            shutil.copyfile(EVIDENCE / "model-v1.json", path)
            with self.assertRaisesRegex(ValueError, "match"):
                load_models("0" * 64, path)
            body = json.loads(path.read_bytes())
            body["models"]["regional-logistic-v1"]["scale"][0] = 0
            path.write_text(json.dumps(body), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "scale"):
                load_models(self.hash, path)


class StateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assets, checksum = load_dataset()
        cls.models, _ = load_models(checksum)
        cls.model = cls.models["reference-v1"]

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / ".local")
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "test.sqlite3")
        self.store.setup()

    def submit(self, key="request-key-random-1", assets=DEMO_IDS, owner="one"):
        return self.store.submit(owner, key, list(assets), (self.model.version, self.model.artifact_hash))

    def assert_code(self, code, operation, *args):
        with self.assertRaises(Denied) as failure:
            operation(*args)
        self.assertEqual(failure.exception.code, code)

    def test_concurrent_submit_is_idempotent_and_scoped(self):
        with ThreadPoolExecutor(6) as pool:
            jobs = list(pool.map(lambda _: self.submit(), range(12)))
        self.assertEqual(len(set(jobs)), 1)
        self.assert_code("request_key_conflict", self.submit, "request-key-random-1", [DEMO_IDS[0]])
        self.assert_code("job_not_found", self.store.get_job, "two", jobs[0])
        second = self.submit(owner="two")
        self.assertNotEqual(jobs[0], second)
        self.assertEqual(len(self.store.list_jobs("two")), 1)

    def test_queue_capacity_and_attempt_fence(self):
        for n in range(MAX_ACTIVE):
            self.submit(key=f"unique-key-capacity-{n}")
        self.assert_code("queue_full", self.submit)
        job = self.store.claim()
        self.assert_code("attempt_changed", self.store.cancel, "one", job["id"], 2)
        self.store.cancel("one", job["id"], 1)
        self.store.cancel("one", job["id"], 1)
        self.assertEqual(self.store.get_job("one", job["id"])["status"], "cancelled")
        self.assert_code("model_changed", self.store.retry, "one", job["id"], 1, "different")
        self.store.retry("one", job["id"], 1, self.model.artifact_hash)
        self.store.retry("one", job["id"], 1, self.model.artifact_hash)
        self.assertEqual(self.store.get_job("one", job["id"])["attempt"], 2)

    def test_partial_cancel_and_retry_with_delayed_stale_worker(self):
        key = self.submit()
        job = self.store.claim()
        computing = Event()
        release = Event()
        calls = []

        def pause_second(asset, model):
            calls.append(asset["id"])
            if asset["id"] == DEMO_IDS[1]:
                computing.set()
                if not release.wait(5):
                    raise TimeoutError()
            return inspect(asset, model)

        worker = Worker(self.store, self.assets, self.models, pause_second)
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(worker.execute, job)
            try:
                self.assertTrue(computing.wait(5))
                self.store.cancel("one", key, 1)
                cancelled = self.store.get_job("one", key)
                self.assertEqual([f["assetId"] for f in cancelled["findings"]], [DEMO_IDS[0]])
                self.store.retry("one", key, 1, self.model.artifact_hash)
                self.store.retry("one", key, 1, self.model.artifact_hash)
            finally:
                release.set()
            result.result(timeout=5)
        pending = self.store.get_job("one", key)
        self.assertEqual((pending["status"], len(pending["findings"])), ("queued", 1))
        worker.execute(self.store.claim())
        done = self.store.get_job("one", key)
        self.assertEqual((done["status"], done["attempt"]), ("completed", 2))
        self.assertEqual([f["assetId"] for f in done["findings"]], list(DEMO_IDS))
        self.assertEqual(calls, [DEMO_IDS[0], DEMO_IDS[1], DEMO_IDS[1]])
        self.assertEqual(done["findings"][0], cancelled["findings"][0])

    def test_restart_recovers_claim_and_keeps_review(self):
        key, asset = self.submit(), DEMO_IDS[0]
        first = self.store.claim()
        self.assertTrue(self.store.record(first, inspect(self.assets[asset], self.model), False))
        entry = {"assetId": asset, "expectedVersion": 0, "disposition": "accept", "reason": "Cosmetic marks"}
        self.store.review("one", key, entry)
        self.assert_code("job_not_found", self.store.review, "two", key, entry)
        self.assert_code("review_version_changed", self.store.review, "one", key, entry)
        self.assert_code("finding_not_found", self.store.review, "one", key, {**entry, "assetId": DEMO_IDS[1]})
        self.store.setup()
        interrupted = self.store.get_job("one", key)
        self.assertEqual((interrupted["status"], interrupted["error"]), ("failed", "worker_interrupted"))
        self.store.retry("one", key, 1, self.model.artifact_hash)
        Worker(self.store, self.assets, self.models).execute(self.store.claim())
        self.store.review("one", key, {**entry, "expectedVersion": 1, "disposition": "hold"})
        finding = self.store.get_job("one", key)["findings"][0]
        self.assertEqual([r["version"] for r in finding["reviews"]], [1, 2])
        self.assertEqual(finding["candidate"], interrupted["findings"][0]["candidate"])
        self.assertTrue(self.store.image("one", key, asset, True).startswith(b"\x89PNG"))
        self.assert_code("job_not_found", self.store.image, "two", key, asset, False)

    def test_processing_failure_is_retryable_and_annotations_are_isolated(self):
        key = self.submit()
        def broken(*_args):
            raise ValueError("private filesystem path")
        Worker(self.store, self.assets, self.models, broken).execute(self.store.claim())
        self.assertEqual(self.store.get_job("one", key)["error"], "inspection_failed")
        self.store.retry("one", key, 1, self.model.artifact_hash)
        Worker(self.store, self.assets, self.models).execute(self.store.claim())
        self.assertEqual(len(self.store.get_job("one", key)["findings"]), 2)
        entry = {"expectedVersion": 0, "label": "roi", "box": [1, 2, 3, 4], "note": "Inspect the lip"}
        self.store.annotate("one", DEMO_IDS[0], entry)
        self.assertEqual(self.store.annotations("two", DEMO_IDS[0]), [])
        self.assert_code("annotation_version_changed", self.store.annotate, "one", DEMO_IDS[0], entry)
        self.assertEqual(self.store.annotations("one", DEMO_IDS[0])[0]["box"], entry["box"])

    def test_second_worker_cannot_acquire_same_store(self):
        with worker_lock(self.store.path), self.assertRaises(OSError), worker_lock(self.store.path):
            self.fail("Second worker unexpectedly acquired lock")


if __name__ == "__main__":
    unittest.main()
