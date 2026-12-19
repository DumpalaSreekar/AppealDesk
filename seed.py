"""Seed past appeals into memory and reset the demo."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from . import config, data
from .memory import LocalMemory, get_store

SEED_VERSION = "1"


def _read_marker() -> dict:
    if config.SEED_MARKER.exists():
        try:
            return json.loads(config.SEED_MARKER.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _write_marker(info: dict) -> None:
    config.SEED_MARKER.write_text(json.dumps(info, indent=2), encoding="utf-8")


def seed_memory(force: bool = False, log=print) -> dict:
    """Load all past appeals into the memory bank.

    force=False: skip when this bank already holds the seed for this mode.
    force=True: delete the bank (and all live outcomes), reset demo state, then seed.
    """
    clinic = data.load_clinic()
    bank = clinic["clinic"]["bank_id"]
    store = get_store()
    items = data.past_memory_items(clinic)
    marker = _read_marker()

    uptodate = (
        not force
        and marker.get("version") == SEED_VERSION
        and marker.get("mode") == store.name
        and marker.get("bank_id") == bank
    )
    if uptodate and isinstance(store, LocalMemory) and store.count(bank) < len(items):
        uptodate = False
    if uptodate:
        return {"seeded": False, "count": len(items), "mode": store.name, "bank_id": bank}

    if force:
        data.reset_state()

    if isinstance(store, LocalMemory):
        store.reset()
        store.ensure_bank(bank)
    else:
        if force:
            store.reset_bank(bank)
        else:
            store.ensure_bank(bank)

    for item in items:
        store.retain(
            bank,
            item["content"],
            timestamp=item["timestamp"],
            context=item["context"],
            document_id=item["document_id"],
            metadata=item["metadata"],
            tags=item["tags"],
        )
        if log:
            log(f"[seed] {item['document_id']} -> {bank} ({store.name})")

    _write_marker({
        "version": SEED_VERSION,
        "mode": store.name,
        "bank_id": bank,
        "count": len(items),
        "seeded_at": datetime.now(timezone.utc).isoformat(),
    })
    return {"seeded": True, "count": len(items), "mode": store.name, "bank_id": bank}
