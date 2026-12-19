"""Clinic data, formatting helpers, and memory item builders."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from . import config

_clinic: dict | None = None


def load_clinic() -> dict:
    global _clinic
    if _clinic is None:
        _clinic = json.loads(config.DATA_FILE.read_text(encoding="utf-8"))
    return _clinic


def payer_name(key: str) -> str:
    return load_clinic()["payers"].get(key, key)


def reason_info(key: str) -> dict:
    return load_clinic()["reasons"].get(key, {"label": key, "short": key, "desc": ""})


def arg_info(key: str) -> dict:
    return load_clinic()["arguments"].get(key, {"label": key, "detail": "", "good": False})


def doc_label(key: str) -> str:
    return load_clinic()["documents"].get(key, key)


def fmt_date(iso: str) -> str:
    try:
        d = datetime.strptime(str(iso)[:10], "%Y-%m-%d")
        return f"{d.day} {d.strftime('%b')} {d.year}"
    except Exception:
        return str(iso)


def inr(amount: Any) -> str:
    """Format a number as Indian rupees with Indian digit grouping, e.g. ₹1,31,500."""
    try:
        n = int(round(float(amount)))
    except Exception:
        return str(amount)
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts: list[str] = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return f"{sign}₹{s}"


# ---------------------------------------------------------------------------
# Runtime state (outcomes recorded in this demo)
# ---------------------------------------------------------------------------

def load_state() -> dict:
    if config.STATE_FILE.exists():
        try:
            raw = json.loads(config.STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("outcomes"), dict):
                if not isinstance(raw.get("custom_denials"), list):
                    raw["custom_denials"] = []
                return raw
        except Exception:
            pass
    return {"outcomes": {}, "custom_denials": []}


def save_state(state: dict) -> None:
    config.STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def reset_state() -> None:
    save_state({"outcomes": {}, "custom_denials": []})


def all_denials(state: dict | None = None) -> list[dict]:
    state = state if state is not None else load_state()
    return list(load_clinic()["denials"]) + list(state.get("custom_denials") or [])


def denial_by_id(denial_id: str) -> dict | None:
    for d in all_denials():
        if d["id"] == denial_id:
            return d
    return None


# ---------------------------------------------------------------------------
# Reading a new denial note
# ---------------------------------------------------------------------------

# Keyword checks in priority order. First rule with the most hits wins.
REASON_RULES: list[tuple[str, list[str]]] = [
    ("late_filing", ["late", "30-day", "30 day", "30 days", "filing limit", "time limit", "after the limit", "delay"]),
    ("code_mismatch", ["code", "icd", "diagnosis mismatch", "diagnosis code"]),
    ("tariff_mismatch", ["tariff", "package rate", "agreed rate", "rate sheet", "above the agreed", "higher than", "excess", "beyond package"]),
    ("preauth_missing", ["pre-auth", "preauth", "pre authori", "prior auth", "authorisation", "authorization", "approval"]),
    ("notes_missing", ["notes", "case sheet", "session record", "medical records", "discharge summary not", "documents were not", "documentation not"]),
]


def detect_reason_key(text: str) -> str:
    """Pick the denial reason that fits the payer's note. Returns 'other' when nothing fits."""
    low = (text or "").lower()
    best_key = "other"
    best_score = 0
    for key, words in REASON_RULES:
        score = sum(1 for w in words if w in low)
        if score > best_score:
            best_key = key
            best_score = score
    return best_key


def extract_claim_no(text: str) -> str:
    m = re.search(r"\b[A-Z]{2,4}[-/]\d{2,6}(?:-\d{2,4})?\b", text or "")
    if m and not m.group(0).upper().startswith("ICD"):
        return m.group(0)
    return ""


def extract_service(text: str) -> str:
    m = re.search(r"\bfor\s+([A-Za-z][A-Za-z0-9 /&+.-]{2,60}?)\s*(?:\(|,|\.|;|\bis\b|\bwas\b|\bwere\b)", text or "", flags=re.IGNORECASE)
    if not m:
        return ""
    value = m.group(1).strip(" -")
    if value.lower() in {"this admission", "the admission", "the claim", "this claim", "the patient", "this patient", "payment", "review", "treatment"}:
        return ""
    return value


def extract_amount(text: str) -> int | None:
    m = re.search(r"(?:INR|Rs\.?|₹)\s*([0-9][0-9,]{2,})", text or "", flags=re.IGNORECASE)
    if not m:
        return None
    try:
        return int(m.group(1).replace(",", ""))
    except Exception:
        return None


def add_custom_denial(note: str, *, payer_key: str, reason_key: str, patient: str = "", service: str = "", billed_amount: int | None = None) -> dict:
    """Save a denial that the user added in the app. Stored in state.json, cleared by Reset demo."""
    state = load_state()
    ids = [d.get("id", "") for d in all_denials(state)]
    nums = [int(m.group(1)) for i in ids if (m := re.fullmatch(r"D-(\d+)", str(i)))]
    new_id = f"D-{max(nums or [200]) + 1}"
    note = (note or "").strip()
    claim_no = extract_claim_no(note) or f"NEW-{new_id.split('-')[-1]}"
    amount = billed_amount if billed_amount is not None else (extract_amount(note) or 0)
    denial = {
        "id": new_id,
        "claim_no": claim_no,
        "patient": (patient or "").strip() or "New patient",
        "payer_key": payer_key,
        "reason_key": reason_key,
        "service": (service or "").strip() or extract_service(note) or "Treatment",
        "billed_amount": int(amount),
        "denied_on": datetime.now(timezone.utc).date().isoformat(),
        "denial_text": note,
        "custom": True,
    }
    state.setdefault("custom_denials", []).append(denial)
    save_state(state)
    return denial


def denial_public(denial: dict, state: dict | None = None) -> dict:
    state = state if state is not None else load_state()
    outcome = state["outcomes"].get(denial["id"])
    r = reason_info(denial["reason_key"])
    return {
        "id": denial["id"],
        "claim_no": denial["claim_no"],
        "patient": denial["patient"],
        "payer_key": denial["payer_key"],
        "payer": payer_name(denial["payer_key"]),
        "reason_key": denial["reason_key"],
        "reason": r["label"],
        "reason_short": r["short"],
        "service": denial["service"],
        "billed_amount": denial["billed_amount"],
        "billed_display": inr(denial["billed_amount"]),
        "denied_on": denial["denied_on"],
        "denied_display": fmt_date(denial["denied_on"]),
        "denial_text": denial["denial_text"],
        "status": (outcome or {}).get("result", "open"),
        "outcome": outcome,
        "custom": bool(denial.get("custom")),
    }


def list_denials_public(state: dict | None = None) -> list[dict]:
    state = state if state is not None else load_state()
    return [denial_public(d, state) for d in all_denials(state)]


def stats(state: dict) -> dict:
    won = lost = recovered = 0
    for out in state["outcomes"].values():
        if out.get("result") == "paid":
            won += 1
            recovered += int(out.get("paid_amount") or 0)
        elif out.get("result") == "rejected":
            lost += 1
    return {"resolved": won + lost, "won": won, "lost": lost, "recovered": recovered, "recovered_display": inr(recovered)}


# ---------------------------------------------------------------------------
# Memory item builders (one memory document per appeal)
# ---------------------------------------------------------------------------

def past_memory_items(clinic: dict | None = None) -> list[dict]:
    c = clinic or load_clinic()
    items: list[dict] = []
    for a in c["past_appeals"]:
        payer = c["payers"][a["payer_key"]]
        r = c["reasons"][a["reason_key"]]
        arg = c["arguments"][a["argument_key"]]
        docs = ", ".join(c["documents"][k] for k in a["doc_keys"])
        if a["outcome"] == "paid":
            outcome_text = f"PAID INR {a['paid_amount']}"
        else:
            outcome_text = "REJECTED (no payment)"
        content = (
            f"Past appeal {a['id']} ({fmt_date(a['appeal_date'])}). "
            f"Payer: {payer}. Service: {a['service']}, billed INR {a['billed_amount']}. "
            f"Denial reason: {r['label']} - {r['desc']} "
            f"Argument used: {arg['label']} - {arg['detail']} "
            f"Documents attached: {docs}. "
            f"Outcome: {outcome_text}."
        )
        items.append({
            "document_id": f"appeal-{a['id']}",
            "content": content,
            "context": f"Past appeal {a['id']} | {payer} | {a['reason_key']} | {a['outcome']}",
            "timestamp": f"{a['appeal_date']}T10:00:00+05:30",
            "tags": [
                "past-appeal",
                f"payer:{a['payer_key']}",
                f"reason:{a['reason_key']}",
                f"outcome:{a['outcome']}",
            ],
            "metadata": {
                "source": "past",
                "case_id": a["id"],
                "payer_key": a["payer_key"],
                "reason_key": a["reason_key"],
                "outcome": a["outcome"],
                "paid_amount": str(a["paid_amount"]),
                "billed_amount": str(a["billed_amount"]),
                "argument_keys": a["argument_key"],
                "doc_keys": ",".join(a["doc_keys"]),
                "service": a["service"],
                "appeal_date": a["appeal_date"],
            },
        })
    return items


def live_memory_item(denial: dict, plan: dict, result: str, paid_amount: int) -> dict:
    """Build the memory document for an appeal that was just resolved in the demo."""
    c = load_clinic()
    payer = c["payers"][denial["payer_key"]]
    r = c["reasons"][denial["reason_key"]]
    arg_key = plan.get("argument_key") or ""
    arg = (
        {"label": plan.get("argument_label") or "General request", "detail": plan.get("argument_detail") or ""}
        if arg_key
        else {"label": plan.get("argument_label") or "General request", "detail": plan.get("argument_detail") or ""}
    )
    doc_keys = list(plan.get("doc_keys") or [])
    docs = ", ".join(c["documents"].get(k, k) for k in doc_keys) or "none"
    today = datetime.now(timezone.utc).date().isoformat()
    if result == "paid":
        outcome_text = f"PAID INR {paid_amount} of INR {denial['billed_amount']}"
    else:
        outcome_text = "REJECTED (no payment)"
    content = (
        f"Appeal result for fresh denial {denial['id']} (claim {denial['claim_no']}, patient {denial['patient']}, resolved {fmt_date(today)}). "
        f"Payer: {payer}. Service: {denial['service']}, billed INR {denial['billed_amount']}. "
        f"Denial reason: {r['label']} - {r['desc']} "
        f"Argument used: {arg['label']} - {arg['detail']} "
        f"Documents attached: {docs}. "
        f"Outcome: {outcome_text}."
    )
    return {
        "document_id": f"live-{denial['id']}",
        "content": content,
        "context": f"Live appeal {denial['id']} | {payer} | {denial['reason_key']} | {result}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "tags": [
            "live-appeal",
            f"payer:{denial['payer_key']}",
            f"reason:{denial['reason_key']}",
            f"outcome:{result}",
        ],
        "metadata": {
            "source": "live",
            "case_id": denial["id"],
            "payer_key": denial["payer_key"],
            "reason_key": denial["reason_key"],
            "outcome": result,
            "paid_amount": str(paid_amount),
            "billed_amount": str(denial["billed_amount"]),
            "argument_keys": arg_key,
            "doc_keys": ",".join(doc_keys),
            "service": denial["service"],
            "appeal_date": today,
        },
    }
