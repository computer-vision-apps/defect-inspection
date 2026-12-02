"""One bounded worker per local SQLite store. No training or egress."""
import logging
from collections.abc import Callable
from threading import Event, Thread
from time import monotonic, perf_counter

from .common import png
from .store import Store
from .synthetic.models import Model
from .synthetic.pipeline import heatmap, observe, predict
from .synthetic.tray import Asset, read_photo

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
                 process: Callable = inspect):
        self.store, self.assets, self.models, self.process = store, assets, models, process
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
            self.wake.wait(.25)

    def execute(self, job: dict) -> None:
        deadline = monotonic() + 20
        try:
            model = self.models.get(job["model"])
            if model is None or job["model_hash"] != model.artifact_hash:
                self.store.fail(job, "model_changed")
                return
            remaining = self.store.remaining(job)
            for index, asset in enumerate(remaining, 1):
                if self.stop.is_set() or monotonic() > deadline:
                    self.store.fail(job, "interrupted_or_timed_out")
                    return
                if not self.store.active(job):
                    return
                result = self.process(self.assets[asset], model)
                if monotonic() > deadline:
                    self.store.fail(job, "interrupted_or_timed_out")
                    return
                if not self.store.record(job, result, index == len(remaining)):
                    return
        except Exception:
            log.error("Inspection item failed for job %s", job["id"])
            self.store.fail(job, "inspection_failed")

    def close(self) -> None:
        self.stop.set()
        self.wake.set()
        self.thread.join()
