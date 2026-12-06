"""Deterministic validation/test split of an official test set, stratified by label and defect type."""
import hashlib
from collections import defaultdict
from typing import Any

from .sources import SPLIT_SEED, VALIDATION_SHARE


def carve_validation(items: list[dict[str, Any]], seed: int = SPLIT_SEED,
                     share: float = VALIDATION_SHARE) -> dict[str, str]:
    """Return a mapping from item id to "val" or "test" for the items of the official test set.

    Every (label, defect type) group gives roughly `share` of its images to validation, chosen by a seeded
    hash of the image id, so the result does not depend on file order. A group with one image goes to test.
    """
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for item in items:
        groups[item["label"], item["primaryDefect"] or ""].append(item["id"])
    assignment: dict[str, str] = {}
    for ids in groups.values():
        ranked = sorted(ids, key=lambda value: hashlib.sha256(f"{seed}:{value}".encode()).hexdigest())
        validation = round(share * len(ranked)) if len(ranked) > 1 else 0
        for position, item_id in enumerate(ranked):
            assignment[item_id] = "val" if position < validation else "test"
    return assignment
