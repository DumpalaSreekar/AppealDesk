"""Memory backends: Hindsight Cloud (primary) and a small local fallback.

Both backends expose the same four calls:
    retain(bank_id, content, *, timestamp, context, document_id, metadata, tags)
    recall(bank_id, query, *, tags, tags_match, max_tokens, budget) -> list[dict]
    reset_bank(bank_id) / reset()
    name -> "hindsight" | "local"

Recall results are plain dicts: id, text, type, context, metadata, tags,
document_id, scores.
"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from . import config

_WORD = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return {w for w in _WORD.findall((text or "").lower()) if len(w) > 2}


# ---------------------------------------------------------------------------
# Local fallback (no Hindsight key)
# ---------------------------------------------------------------------------

class LocalMemory:
    name = "local"

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()

    # storage ---------------------------------------------------------------
    def _read(self) -> dict:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and isinstance(raw.get("banks"), dict):
                    return raw
            except Exception:
                pass
        return {"banks": {}}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    # API ---------------------------------------------------------------------
    def reset(self) -> None:
        with self._lock:
            self._write({"banks": {}})

    def reset_bank(self, bank_id: str) -> None:
        with self._lock:
            data = self._read()
            data["banks"].pop(bank_id, None)
            self._write(data)

    def ensure_bank(self, bank_id: str) -> None:
        with self._lock:
            data = self._read()
            data["banks"].setdefault(bank_id, [])
            self._write(data)

    def count(self, bank_id: str) -> int:
        with self._lock:
            return len(self._read()["banks"].get(bank_id, []))

    def retain(
        self,
        bank_id: str,
        content: str,
        *,
        timestamp: str | None = None,
        context: str | None = None,
        document_id: str | None = None,
        metadata: dict[str, str] | None = None,
        tags: list[str] | None = None,
    ) -> dict:
        item = {
            "id": document_id or f"doc-{abs(hash(content))}",
            "document_id": document_id,
            "text": content,
            "type": "world",
            "context": context,
            "metadata": {str(k): str(v) for k, v in (metadata or {}).items()},
            "tags": [str(t) for t in (tags or [])],
            "timestamp": timestamp,
        }
        with self._lock:
            data = self._read()
            bank = data["banks"].setdefault(bank_id, [])
            if document_id:
                bank = [x for x in bank if x.get("document_id") != document_id]
            bank.append(item)
            data["banks"][bank_id] = bank
            self._write(data)
        return {"ok": True}

    def recall(
        self,
        bank_id: str,
        query: str,
        *,
        tags: list[str] | None = None,
        tags_match: str = "all",
        max_tokens: int = 8192,
        budget: str = "high",
    ) -> list[dict]:
        with self._lock:
            bank = list(self._read()["banks"].get(bank_id, []))
        wanted = set(tags or [])
        q_tokens = _tokens(query) | {t.replace(":", " ").replace("-", " ") for t in wanted}
        q_tokens = set().union(*(_tokens(t) for t in q_tokens)) if q_tokens else set()
        scored: list[tuple[float, dict]] = []
        for item in bank:
            item_tags = set(item.get("tags") or [])
            if wanted:
                if tags_match in ("all", "all_strict") and not wanted.issubset(item_tags):
                    continue
                if tags_match not in ("all", "all_strict") and not (wanted & item_tags):
                    continue
            words = _tokens(item.get("text") or "") | _tokens(item.get("context") or "")
            overlap = len(q_tokens & words)
            score = overlap / (len(q_tokens) or 1) + (0.05 if overlap else 0)
            scored.append((score, item))
        scored.sort(key=lambda pair: (pair[0], str(pair[1].get("timestamp") or "")), reverse=True)
        results: list[dict] = []
        for score, item in scored[:24]:
            results.append({
                "id": item.get("id"),
                "text": item.get("text") or "",
                "type": item.get("type") or "world",
                "context": item.get("context"),
                "metadata": dict(item.get("metadata") or {}),
                "tags": list(item.get("tags") or []),
                "document_id": item.get("document_id"),
                "scores": {"final": round(score, 3)},
            })
        return results


# ---------------------------------------------------------------------------
# Hindsight Cloud
# ---------------------------------------------------------------------------

class HindsightMemory:
    name = "hindsight"

    def __init__(self, base_url: str, api_key: str):
        from hindsight_client import Hindsight

        self._client = Hindsight(base_url=base_url, api_key=api_key, timeout=180)

    @staticmethod
    def _is_exists_error(exc: Exception) -> bool:
        msg = str(exc).lower()
        return any(word in msg for word in ("exist", "conflict", "already", "409"))

    def ensure_bank(self, bank_id: str) -> None:
        try:
            self._client.create_bank(bank_id=bank_id)
        except Exception as exc:
            if not self._is_exists_error(exc):
                raise

    def reset_bank(self, bank_id: str) -> None:
        try:
            self._client.delete_bank(bank_id)
        except Exception:
            pass
        self.ensure_bank(bank_id)

    def retain(
        self,
        bank_id: str,
        content: str,
        *,
        timestamp: str | None = None,
        context: str | None = None,
        document_id: str | None = None,
        metadata: dict[str, str] | None = None,
        tags: list[str] | None = None,
    ) -> dict:
        response = self._client.retain(
            bank_id=bank_id,
            content=content,
            timestamp=timestamp,
            context=context,
            document_id=document_id,
            metadata={str(k): str(v) for k, v in (metadata or {}).items()},
            tags=tags,
        )
        return {"ok": True, "response": str(response)[:200]}

    def recall(
        self,
        bank_id: str,
        query: str,
        *,
        tags: list[str] | None = None,
        tags_match: str = "all",
        max_tokens: int = 8192,
        budget: str = "high",
    ) -> list[dict]:
        response = self._client.recall(
            bank_id=bank_id,
            query=query,
            tags=tags or None,
            tags_match=tags_match,
            max_tokens=max_tokens,
            budget=budget,
        )
        out: list[dict] = []
        for r in response.results or []:
            rtype = getattr(r, "type", None)
            rtype = getattr(rtype, "value", rtype)
            raw_tags = getattr(r, "tags", None) or []
            clean_tags = [getattr(t, "value", t) for t in raw_tags]
            scores = getattr(r, "scores", None)
            final = getattr(scores, "final", None) if scores is not None else None
            out.append({
                "id": getattr(r, "id", None),
                "text": getattr(r, "text", "") or "",
                "type": rtype,
                "context": getattr(r, "context", None),
                "metadata": dict(getattr(r, "metadata", None) or {}),
                "tags": clean_tags,
                "document_id": getattr(r, "document_id", None),
                "scores": {"final": final},
            })
        return out


# ---------------------------------------------------------------------------
# Store selection
# ---------------------------------------------------------------------------

_stores: dict[str, object] = {}
_store_lock = threading.Lock()


def get_store():
    mode = config.memory_mode()
    with _store_lock:
        if mode in _stores:
            return _stores[mode]
        if mode == "hindsight":
            if not config.HINDSIGHT_API_KEY:
                raise RuntimeError("MEMORY_BACKEND=hindsight but HINDSIGHT_API_KEY is empty.")
            store: object = HindsightMemory(config.HINDSIGHT_BASE_URL, config.HINDSIGHT_API_KEY)
        else:
            store = LocalMemory(config.LOCAL_MEMORY_FILE)
        _stores[mode] = store
        return store
