#!/usr/bin/env python3
"""Reset the clinic memory bank and load all past appeals.

Usage:
    python scripts/seed.py            # uses Hindsight when HINDSIGHT_API_KEY is set, else local fallback
    MEMORY_BACKEND=local python scripts/seed.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, seed  # noqa: E402


def main() -> int:
    print(f"Memory mode: {config.memory_mode()}  |  LLM mode: {config.llm_mode()}")
    if config.memory_mode() == "hindsight":
        print(f"Hindsight base URL: {config.HINDSIGHT_BASE_URL}")
    try:
        info = seed.seed_memory(force=True, log=None)
    except Exception as exc:
        print(f"Seed failed: {type(exc).__name__}: {exc}")
        return 1
    print(f"Done. Seeded {info['count']} past appeals into bank '{info['bank_id']}' ({info['mode']}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
