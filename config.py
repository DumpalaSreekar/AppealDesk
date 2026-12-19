"""Settings loaded from the .env file at the project root."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_FILE = ROOT / "data" / "clinic.json"
STATE_FILE = ROOT / "data" / "state.json"
SEED_MARKER = ROOT / "data" / ".seed.json"
LOCAL_MEMORY_FILE = ROOT / "data" / "local_memory.json"
STATIC_DIR = ROOT / "static"

HINDSIGHT_API_KEY = os.getenv("HINDSIGHT_API_KEY", "").strip()
HINDSIGHT_BASE_URL = os.getenv("HINDSIGHT_BASE_URL", "https://api.hindsight.ai").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
# auto | hindsight | local. "auto" uses Hindsight when a key is present.
MEMORY_BACKEND = os.getenv("MEMORY_BACKEND", "auto").strip().lower()


def memory_mode() -> str:
    """Return 'hindsight' when a Hindsight Cloud key is set, else 'local'."""
    if MEMORY_BACKEND == "local":
        return "local"
    if MEMORY_BACKEND == "hindsight" or HINDSIGHT_API_KEY:
        return "hindsight"
    return "local"


def llm_mode() -> str:
    """Return 'groq' when a Groq key is set, else 'template'."""
    return "groq" if GROQ_API_KEY else "template"
