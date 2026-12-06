"""SQLite state transitions and the atomic per-view finding fence."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

MAX_ACTIVE = 4
MAX_JOBS = 200
MAX_ATTEMPTS = 5


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def minutes_ago(minutes: int) -> str:
    return (datetime.now(UTC) - timedelta(minutes=minutes)).isoformat(timespec="milliseconds")


class Denied(Exception):
    def __init__(self, status: int, code: str):
        self.status, self.code = status, code
        super().__init__(code)


class Store:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connection(self, write: bool = False):
        db = sqlite3.connect(self.path, timeout=2, autocommit=True)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            if write:
                db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        finally:
            db.close()

    def setup(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            scripts = sorted((Path(__file__).parent / "migrations").glob("[0-9][0-9][0-9]_*.sql"))
            if version > len(scripts):
                raise ValueError("The database was written by a newer version of this app")
            for script in scripts[version:]:
                db.executescript("BEGIN IMMEDIATE;\n" + script.read_text(encoding="utf-8") + "\nCOMMIT;")
        with self.connection(write=True) as db:
            db.execute("UPDATE jobs SET status='failed', error='worker_interrupted', updated_at=? "
                       "WHERE status='running'", (now(),))

    @staticmethod
    def owned(db: sqlite3.Connection, owner: str, job_id: str) -> sqlite3.Row:
        row = db.execute("SELECT * FROM jobs WHERE id=? AND owner=?", (job_id, owner)).fetchone()
        if row is None:
            raise Denied(404, "job_not_found")
        return row

    @staticmethod
    def capacity(db: sqlite3.Connection, limit: int = MAX_ACTIVE) -> None:
        count = db.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
        if count >= limit:
            raise Denied(429, "queue_full")

    def submit(self, owner: str, key: str, assets: list[str], model: tuple[str, str], *,
               category: str = "synthetic-tray", policy: dict | None = None, capacity: int = MAX_ACTIVE) -> str:
        """Queue a job once per (owner, key). Repeating the same request returns the same job."""
        payload, rule = json.dumps(assets), json.dumps(policy or {}, sort_keys=True)
        with self.connection(write=True) as db:
            existing = db.execute("""SELECT id, assets, model, category, policy FROM jobs
                                     WHERE owner=? AND request_key=?""", (owner, key)).fetchone()
            if existing:
                same = (existing["assets"], existing["model"], existing["category"], existing["policy"])
                if same != (payload, model[0], category, rule):
                    raise Denied(409, "request_key_conflict")
                return existing["id"]
            self.capacity(db, capacity)
            if db.execute("SELECT count(*) FROM jobs").fetchone()[0] >= MAX_JOBS:
                raise Denied(429, "local_history_full")
            job_id, stamp = uuid4().hex, now()
            db.execute("""INSERT INTO jobs (id, owner, request_key, assets, model, model_hash, status, attempt,
                          created_at, updated_at, error, category, policy)
                          VALUES (?,?,?,?,?,?,'queued',1,?,?,NULL,?,?)""",
                       (job_id, owner, key, payload, *model, stamp, stamp, category, rule))
            return job_id

    def purge_before(self, cutoff: str) -> int:
        """Delete everything created before `cutoff` (an ISO timestamp) and return how many rows went.

        Jobs that are queued or running stay, so a batch is never pulled away while it is being worked on.
        Reviews and findings go with their job, in dependency order.
        """
        with self.connection(write=True) as db:
            old = "SELECT id FROM jobs WHERE created_at < ? AND status NOT IN ('queued','running')"
            removed = 0
            for table in ("review_events", "findings"):
                removed += db.execute(f"DELETE FROM {table} WHERE job_id IN ({old})", (cutoff,)).rowcount
            removed += db.execute("DELETE FROM jobs WHERE created_at < ? AND status NOT IN ('queued','running')",
                                  (cutoff,)).rowcount
            for table in ("uploads", "policies", "annotations"):
                removed += db.execute(f"DELETE FROM {table} WHERE created_at < ?", (cutoff,)).rowcount
            return removed

    def list_jobs(self, owner: str) -> list[dict]:
        with self.connection() as db:
            rows = db.execute("""SELECT id,model,category,status,attempt,created_at AS createdAt,
                              json_array_length(assets) AS total FROM jobs WHERE owner=?
                              ORDER BY created_at DESC, id DESC LIMIT 30""", (owner,))
            return [dict(row) for row in rows]

    def get_job(self, owner: str, job_id: str) -> dict:
        with self.connection() as db:
            db.execute("BEGIN")
            job = self.owned(db, owner, job_id)
            findings = db.execute("SELECT asset_id,result FROM findings WHERE job_id=?", (job_id,)).fetchall()
            history = db.execute("""SELECT asset_id,version,disposition,reason,created_at AS createdAt
                                    FROM review_events WHERE job_id=? ORDER BY version""", (job_id,))
            reviews: dict[str, list[dict]] = {}
            for event in history:
                reviews.setdefault(event["asset_id"], []).append(
                    {key: event[key] for key in ("version", "disposition", "reason", "createdAt")})
            results = {row["asset_id"]: {**json.loads(row["result"]), "assetId": row["asset_id"],
                                         "reviews": reviews.get(row["asset_id"], [])} for row in findings}
            assets = json.loads(job["assets"])
            return {"id": job_id, "category": job["category"], "policy": json.loads(job["policy"]),
                    "modelVersion": job["model"], "modelSha256": job["model_hash"],
                    "status": job["status"], "attempt": job["attempt"], "assets": assets, "error": job["error"],
                    "createdAt": job["created_at"], "updatedAt": job["updated_at"],
                    "findings": [results[a] for a in assets if a in results]}

    def cancel(self, owner: str, job_id: str, attempt: int) -> None:
        with self.connection(write=True) as db:
            row = self.owned(db, owner, job_id)
            if row["attempt"] != attempt:
                raise Denied(409, "attempt_changed")
            if row["status"] == "cancelled":
                return
            if row["status"] not in ("queued", "running"):
                raise Denied(409, "job_finished")
            db.execute("UPDATE jobs SET status='cancelled', updated_at=? WHERE id=?", (now(), job_id))

    def retry(self, owner: str, job_id: str, attempt: int, model_hash: str | None) -> None:
        with self.connection(write=True) as db:
            row = self.owned(db, owner, job_id)
            if row["attempt"] == attempt+1:
                return
            if row["attempt"] != attempt:
                raise Denied(409, "attempt_changed")
            if row["status"] not in ("cancelled", "failed"):
                raise Denied(409, "job_not_retryable")
            if attempt >= MAX_ATTEMPTS:
                raise Denied(409, "retry_limit")
            if row["model_hash"] != model_hash:
                raise Denied(409, "model_changed")
            self.capacity(db)
            db.execute("UPDATE jobs SET status='queued', attempt=attempt+1, updated_at=?, error=NULL WHERE id=?",
                       (now(), job_id))

    def claim(self) -> dict | None:
        with self.connection(write=True) as db:
            row = db.execute("""UPDATE jobs SET status='running', updated_at=?
                                WHERE id=(SELECT id FROM jobs WHERE status='queued' ORDER BY updated_at,id LIMIT 1)
                                RETURNING *""", (now(),)).fetchone()
            return dict(row) if row else None

    def remaining(self, job: dict) -> list[str]:
        with self.connection() as db:
            completed = {row[0] for row in db.execute("SELECT asset_id FROM findings WHERE job_id=?", (job["id"],))}
            return [asset for asset in json.loads(job["assets"]) if asset not in completed]

    def active(self, job: dict) -> bool:
        with self.connection() as db:
            return self.fence(db, job)

    @staticmethod
    def fence(db: sqlite3.Connection, job: dict) -> bool:
        return db.execute("SELECT 1 FROM jobs WHERE id=? AND status='running' AND attempt=?",
                          (job["id"], job["attempt"])).fetchone() is not None

    def record(self, job: dict, result: tuple[str, dict, bytes, bytes], complete: bool) -> bool:
        asset, finding, aligned, overlay = result
        with self.connection(write=True) as db:
            if not self.fence(db, job):
                return False
            db.execute("""INSERT INTO findings VALUES (?,?,?,?,?) ON CONFLICT(job_id,asset_id) DO NOTHING""",
                       (job["id"], asset, json.dumps(finding, allow_nan=False), aligned, overlay))
            if complete:
                db.execute("UPDATE jobs SET status='completed', updated_at=? WHERE id=?", (now(), job["id"]))
            return True

    def fail(self, job: dict, code: str) -> None:
        with self.connection(write=True) as db:
            if self.fence(db, job):
                db.execute("UPDATE jobs SET status='failed', error=?, updated_at=? WHERE id=?",
                           (code, now(), job["id"]))

    def image(self, owner: str, job_id: str, asset: str, overlay: bool) -> bytes:
        with self.connection() as db:
            self.owned(db, owner, job_id)
            column = "overlay" if overlay else "aligned"
            row = db.execute(f"SELECT {column} FROM findings WHERE job_id=? AND asset_id=?", (job_id, asset)).fetchone()
            if row is None:
                raise Denied(404, "finding_not_found")
            return row[0]

    def review(self, owner: str, job_id: str, event: dict) -> None:
        asset, base = event["assetId"], event["expectedVersion"]
        with self.connection(write=True) as db:
            self.owned(db, owner, job_id)
            if not db.execute("SELECT 1 FROM findings WHERE job_id=? AND asset_id=?", (job_id, asset)).fetchone():
                raise Denied(404, "finding_not_found")
            version = db.execute("SELECT coalesce(max(version),0) FROM review_events WHERE job_id=? AND asset_id=?",
                                 (job_id, asset)).fetchone()[0]
            if version != base:
                raise Denied(409, "review_version_changed")
            if version >= 20:
                raise Denied(409, "review_history_full")
            db.execute("INSERT INTO review_events VALUES (?,?,?,?,?,?)",
                       (job_id, asset, version+1, event["disposition"], event["reason"], now()))

    def annotations(self, owner: str, asset: str) -> list[dict]:
        with self.connection() as db:
            rows = db.execute("""SELECT version,label,box,note,created_at AS createdAt FROM annotations
                                 WHERE owner=? AND asset_id=? ORDER BY version""", (owner, asset))
            return [{**dict(row), "box": json.loads(row["box"])} for row in rows]

    def annotate(self, owner: str, asset: str, entry: dict) -> None:
        with self.connection(write=True) as db:
            version = db.execute("SELECT coalesce(max(version),0) FROM annotations WHERE owner=? AND asset_id=?",
                                 (owner, asset)).fetchone()[0]
            if version != entry["expectedVersion"]:
                raise Denied(409, "annotation_version_changed")
            if version >= 30 or db.execute("SELECT count(*) FROM annotations").fetchone()[0] >= 6000:
                raise Denied(429, "annotation_history_full")
            db.execute("INSERT INTO annotations VALUES (?,?,?,?,?,?,?)",
                       (owner, asset, version+1, entry["label"], json.dumps(entry["box"]), entry["note"], now()))
