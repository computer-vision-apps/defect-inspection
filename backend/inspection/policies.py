"""Saved threshold policies. Saving never overwrites: every save is a new version.

Version 1 of every (category, model) is the built-in default chosen on the validation split. Saved versions start
at 2. A policy is private to the browser session that saved it.
"""
import json
from typing import Any

from .store import Denied, Store, now

BUILT_IN = 1
MAX_VERSION = 50


class PolicyStore:
    def __init__(self, store: Store):
        self.store = store

    def list(self, owner: str, category: str, model: str) -> list[dict[str, Any]]:
        with self.store.connection() as db:
            rows = db.execute("""SELECT version, low, high, note, counts, created_at FROM policies
                                 WHERE owner=? AND category=? AND model=? ORDER BY version""",
                              (owner, category, model))
            return [{"version": row["version"], "low": row["low"], "high": row["high"], "note": row["note"],
                     "counts": json.loads(row["counts"]), "createdAt": row["created_at"]} for row in rows]

    def latest(self, owner: str, category: str, model: str) -> int:
        saved = self.list(owner, category, model)
        return saved[-1]["version"] if saved else BUILT_IN

    def add(self, owner: str, category: str, model: str, expected: int, *, low: float, high: float,
            note: str, counts: dict[str, Any]) -> int:
        """Save a new version. `expected` is the latest version the caller has seen (1 when nothing is saved)."""
        with self.store.connection(write=True) as db:
            current = db.execute("""SELECT coalesce(max(version), 1) FROM policies
                                    WHERE owner=? AND category=? AND model=?""", (owner, category, model)).fetchone()[0]
            if current != expected:
                raise Denied(409, "policy_version_changed")
            if current >= MAX_VERSION:
                raise Denied(429, "policy_history_full")
            db.execute("INSERT INTO policies VALUES (?,?,?,?,?,?,?,?,?)",
                       (owner, category, model, current + 1, low, high, note, json.dumps(counts), now()))
            return current + 1
