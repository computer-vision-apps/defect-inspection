"""One bounded worker per local SQLite store. No training or egress."""
import logging
from collections.abc import Callable
from threading import Event, Thread
from time import monotonic, perf_counter

from .common import png
from .real import RealInspector
from .store import Store, minutes_ago
from .synthetic.models import Model
from .synthetic.pipeline import heatmap, observe, predict
from .synthetic.tray import Asset, read_photo

SYNTHETIC = "synthetic-tray"
log = logging.getLogger(__name__)


def inspect(asset: Asset, model: Model) -> tuple[str, dict, bytes, bytes]:
    start = perf_counter()
    obs = observe(read_photo(asset))
    finding = predict(obs, model.adapter, model.thresholds)
    aligned, evidence = png(obs.aligned), png(heatmap(obs, finding))
    finding["latencyMs"] = (perf_counter()-start)*1000
    return asset["id"], finding, aligned, evidence


class Worker:
    def __init__(self, store: Store, assets: dict[str, Asset], models: dict[str, Model],
                 process: Callable = inspect, *, real: RealInspector | None = None, job_seconds: float = 20,
                 ttl_minutes: int | None = None):
        self.store, self.assets, self.models, self.process = store, assets, models, process
        self.real, self.job_seconds, self.ttl_minutes = real, job_seconds, ttl_minutes
        self.last_purge = 0.0
        self.stop, self.wake = Event(), Event()
        self.thread = Thread(target=self.run, name="inspection-worker")

    def run(self) -> None:
        while not self.stop.is_set():
            self.wake.clear()
            try:
                job = self.store.claim()
                if job:
                    self.execute(job)
                    continue
            except Exception:
                log.exception("Inspection worker storage operation failed")
            self.expire()
            self.wake.wait(.25)

    def expire(self) -> None:
        """In the public demo, delete photos, batches and decisions that are older than the retention time."""
        if self.ttl_minutes is None or monotonic() - self.last_purge < 30:
            return
        self.last_purge = monotonic()
        try:
            self.store.purge_before(minutes_ago(self.ttl_minutes))
        except Exception:
            log.exception("Deleting expired demo data failed")

    def execute(self, job: dict) -> None:
        deadline = monotonic() + self.job_seconds
        try:
            run = self.runner(job)
            if run is None:
                self.store.fail(job, "model_changed")
                return
            remaining = self.store.remaining(job)
            for index, asset in enumerate(remaining, 1):
                if self.stop.is_set() or monotonic() > deadline:
                    self.store.fail(job, "interrupted_or_timed_out")
                    return
                if not self.store.active(job):
                    return
                result = run(asset)
                if monotonic() > deadline:
                    self.store.fail(job, "interrupted_or_timed_out")
                    return
                if not self.store.record(job, result, index == len(remaining)):
                    return
        except Exception:
            log.error("Inspection item failed for job %s", job["id"])
            self.store.fail(job, "inspection_failed")

    def runner(self, job: dict) -> Callable[[str], tuple[str, dict, bytes, bytes]] | None:
        """A function that inspects one photo of this job, or None if the job's model is no longer the current file."""
        if job["category"] == SYNTHETIC:
            model = self.models.get(job["model"])
            if model is None or job["model_hash"] != model.artifact_hash:
                return None
            return lambda asset: self.process(self.assets[asset], model)
        record = self.real.library.categories.get(job["category"]) if self.real else None
        entry = record.models.get(job["model"]) if record else None
        if self.real is None or entry is None or entry.sha256 != job["model_hash"]:
            return None
        inspector = self.real
        return lambda asset: inspector.inspect(job, asset)

    def close(self) -> None:
        self.stop.set()
        self.wake.set()
        self.thread.join()
