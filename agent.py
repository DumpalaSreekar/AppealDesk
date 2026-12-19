"""The appeal agent: recall past appeals from memory, build a playbook, write the letter.

Memory flow (memory ON):
  1. recall memories for this payer + denial reason from the clinic's bank
  2. count wins and losses per argument and per document -> playbook
  3. pick the plan (main argument + documents)
  4. ask the LLM to write the letter using the plan and the recalled record

When a denial is later marked paid or rejected, the outcome is retained as a new
memory. The next recall includes it, so the playbook updates.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from . import config, data, llm
from .memory import get_store

FALLBACK_ARGUMENT = {
    "preauth_missing": "phone_preauth_ref",
    "notes_missing": "signed_session_notes",
    "code_mismatch": "doctor_correction_letter",
    "late_filing": "portal_outage_proof",
    "tariff_mismatch": "agreed_rate_sheet",
    "other": "note_specific_review",
}

GOOD_ARG_DOCS = {
    "phone_preauth_ref": ["call_reference_note", "discharge_summary", "admission_record"],
    "signed_session_notes": ["session_notes", "prescription", "attendance_sheet"],
    "doctor_correction_letter": ["doctor_correction_letter", "prescription"],
    "agreed_rate_sheet": ["rate_sheet", "invoice"],
    "portal_outage_proof": ["portal_error_screenshot", "filing_ticket"],
    "note_specific_review": ["invoice", "policy_copy"],
}

GENERIC_PLAN = {
    "argument_key": None,
    "argument_label": "General request for reconsideration",
    "argument_detail": "Ask the payer to review the denial again, without a specific argument or extra proof.",
    "doc_keys": ["invoice", "policy_copy"],
    "is_fallback": False,
    "generic": True,
}

SYSTEM_PROMPT = (
    "You are AppealDesk, the appeal-writing assistant for Nova Clinic, a small multi-speciality clinic in Hyderabad, India. "
    "You write short, factual appeal letters to insurance companies in clear Indian English.\n"
    "Rules:\n"
    "- Use only the facts in the message below. Never invent policy numbers, dates, call references, ticket numbers, names, or amounts.\n"
    "- Never claim what a policy covers or what an enclosed document says unless the payer's note gives that fact. Name each enclosure only. Do not invent coverage terms, diagnoses, treatments, test results, or what a document shows.\n"
    "- Never write bracketed placeholders such as [Patient Name] or [Date]. If a fact is missing, leave it out.\n"
    "- Write plain text only: no markdown, no bold, no headings.\n"
    "- Write rupee amounts like ₹31,500.\n"
    "- Do not give medical advice or promise medical outcomes.\n"
    "- Do not mention AI, memory systems, Hindsight, or past chats in the letter.\n"
    "- Do not mention internal appeal IDs (for example AP-107) in the letter. Say 'our earlier appeals' or 'similar appeals' instead.\n"
    "- The letter must be 160 to 240 words.\n"
)


# ---------------------------------------------------------------------------
# Recall and playbook
# ---------------------------------------------------------------------------

def _recall_query(denial: dict, clinic: dict) -> str:
    r = clinic["reasons"][denial["reason_key"]]
    return (
        f"{clinic['payers'][denial['payer_key']]} insurance appeal. Denial reason: {r['label']}. "
        f"{r['desc']} What argument and documents won or lost past appeals for this denial? "
        f"Denial text: {denial['denial_text']}"
    )


def _tags_for(denial: dict) -> list[str]:
    return [f"payer:{denial['payer_key']}", f"reason:{denial['reason_key']}"]


def _recall(store, bank: str, denial: dict, query: str) -> list[dict]:
    """Ask memory for past appeals of this payer and reason."""
    try:
        # "all_strict": only memories that carry both tags (Hindsight skips untagged memories).
        raw = store.recall(bank, query, tags=_tags_for(denial), tags_match="all_strict", max_tokens=8192, budget="high")
    except Exception:
        raw = []
    # If tag filtering is not available or returned nothing useful, retry without tags.
    if not any((r.get("metadata") or {}).get("case_id") for r in raw):
        extra = store.recall(bank, query, max_tokens=8192, budget="high")
        seen = {r.get("id") for r in raw}
        for r in extra:
            if r.get("id") not in seen:
                raw.append(r)
    return raw


def extract_cases(results: list[dict], denial: dict) -> list[dict]:
    """Group recalled memories by appeal (document) and keep only matching payer + reason."""
    cases: dict[str, dict] = {}
    for r in results:
        md = r.get("metadata") or {}
        cid = md.get("case_id")
        if not cid:
            continue
        if md.get("payer_key") != denial["payer_key"] or md.get("reason_key") != denial["reason_key"]:
            continue
        if cid not in cases:
            try:
                paid = int(float(md.get("paid_amount") or 0))
            except Exception:
                paid = 0
            try:
                billed = int(float(md.get("billed_amount") or 0))
            except Exception:
                billed = 0
            cases[cid] = {
                "case_id": cid,
                "outcome": md.get("outcome") or "",
                "paid_amount": paid,
                "billed_amount": billed,
                "argument_keys": [k for k in (md.get("argument_keys") or "").split(",") if k],
                "doc_keys": [k for k in (md.get("doc_keys") or "").split(",") if k],
                "service": md.get("service") or "",
                "appeal_date": md.get("appeal_date") or "",
                "source": md.get("source") or "past",
                "facts": [],
            }
        text = (r.get("text") or "").strip()
        if text and text not in cases[cid]["facts"] and len(cases[cid]["facts"]) < 2:
            cases[cid]["facts"].append(text)
    out = list(cases.values())
    out.sort(key=lambda c: str(c["appeal_date"]), reverse=True)
    return out


def build_playbook(cases: list[dict], denial: dict, clinic: dict) -> dict:
    """Turn recalled appeals into win/loss counts per argument and per document."""
    payer = clinic["payers"][denial["payer_key"]]
    reason = clinic["reasons"][denial["reason_key"]]["label"]
    playbook = {
        "payer": payer,
        "reason": reason,
        "payer_key": denial["payer_key"],
        "reason_key": denial["reason_key"],
        "cases": len(cases),
        "wins": 0,
        "losses": 0,
        "win_rate": 0,
        "winning": [],
        "dead_ends": [],
        "docs": [],
        "primary": None,
        "fallback_used": True,
    }
    if not cases:
        return playbook

    arg_stats: dict[str, dict] = {}
    doc_stats: dict[str, dict] = {}
    wins = losses = 0
    for c in cases:
        won = c["outcome"] == "paid"
        wins += 1 if won else 0
        losses += 0 if won else 1
        for k in c["argument_keys"]:
            a = arg_stats.setdefault(k, {"key": k, "wins": 0, "losses": 0, "total": 0, "good": False, "label": k, "detail": "", "rate": 0})
            a["wins" if won else "losses"] += 1
            a["total"] += 1
        for k in c["doc_keys"]:
            d = doc_stats.setdefault(k, {"key": k, "in_wins": 0, "in_losses": 0})
            d["in_wins" if won else "in_losses"] += 1

    for k, a in arg_stats.items():
        info = data.arg_info(k)
        a["label"] = info["label"]
        a["detail"] = info["detail"]
        a["good"] = bool(info.get("good"))
        a["rate"] = round(100 * a["wins"] / a["total"]) if a["total"] else 0

    winning = sorted(
        [a for a in arg_stats.values() if a["wins"] > 0],
        key=lambda a: (-a["wins"], a["losses"], not a["good"], a["label"]),
    )
    dead_ends = sorted(
        [a for a in arg_stats.values() if a["wins"] == 0],
        key=lambda a: (-a["losses"], a["label"]),
    )
    primary = winning[0] if winning else None

    docs_out: list[dict] = []
    if primary:
        won_with = [c for c in cases if c["outcome"] == "paid" and primary["key"] in c["argument_keys"]]
        total_w = len(won_with)
        counts: dict[str, int] = {}
        for c in won_with:
            for k in c["doc_keys"]:
                counts[k] = counts.get(k, 0) + 1
        for k, n in counts.items():
            docs_out.append({
                "key": k,
                "label": data.doc_label(k),
                "in_wins": n,
                "of": total_w,
                "essential": n == total_w,
            })
        docs_out.sort(key=lambda d: (not d["essential"], -d["in_wins"], d["label"]))

    playbook.update({
        "cases": len(cases),
        "wins": wins,
        "losses": losses,
        "win_rate": round(100 * wins / len(cases)),
        "winning": winning,
        "dead_ends": dead_ends,
        "docs": docs_out,
        "primary": primary,
        "fallback_used": primary is None,
    })
    return playbook


def choose_plan(playbook: dict | None, denial: dict, clinic: dict) -> dict:
    """Pick the main argument and documents for the new appeal."""
    if playbook is None:
        return {
            **GENERIC_PLAN,
            "docs": [data.doc_label(k) for k in GENERIC_PLAN["doc_keys"]],
        }
    primary = playbook.get("primary")
    if primary:
        doc_keys = [d["key"] for d in playbook.get("docs", [])]
        if not doc_keys:
            doc_keys = list(GOOD_ARG_DOCS.get(primary["key"], ["invoice"]))
        return {
            "argument_key": primary["key"],
            "argument_label": primary["label"],
            "argument_detail": primary["detail"],
            "doc_keys": doc_keys,
            "docs": [data.doc_label(k) for k in doc_keys],
            "is_fallback": False,
            "generic": False,
        }
    # Memory is ON but no winning approach is on record: try the known good approach for this reason.
    key = FALLBACK_ARGUMENT.get(denial["reason_key"], "generic_urgency")
    info = data.arg_info(key)
    doc_keys = list(GOOD_ARG_DOCS.get(key, ["invoice"]))
    return {
        "argument_key": key,
        "argument_label": info["label"],
        "argument_detail": info["detail"],
        "doc_keys": doc_keys,
        "docs": [data.doc_label(k) for k in doc_keys],
        "is_fallback": True,
        "generic": False,
    }


# ---------------------------------------------------------------------------
# Letter writing
# ---------------------------------------------------------------------------

def _clean_letter(text: str) -> str:
    t = (text or "").strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\n?", "", t)
        t = re.sub(r"\n?```$", "", t).strip()
    t = t.replace("**", "")
    t = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _user_prompt(denial: dict, clinic: dict, memory_on: bool, playbook: dict | None, cases: list[dict], plan: dict) -> str:
    payer = clinic["payers"][denial["payer_key"]]
    r = clinic["reasons"][denial["reason_key"]]
    lines = [
        "Denial to appeal:",
        f"- Payer: {payer}",
        f"- Patient: {denial['patient'] if denial['patient'] != 'New patient' else 'not given in the note (write \'the patient\', no placeholders)'}",
        f"- Claim number: {denial['claim_no']}",
        f"- Service: {denial['service']}",
        f"- Billed amount: {data.inr(denial['billed_amount'])}",
        f"- Denied on: {data.fmt_date(denial['denied_on'])}",
        f"- Denial reason: {r['label']} ({r['desc']})",
        f"- Payer's note (answer this exact note): \"{denial['denial_text']}\"",
        "",
    ]
    if memory_on:
        lines.append("What memory says about this payer and denial reason:")
        if playbook and playbook.get("cases"):
            lines.append(f"- Record: {playbook['wins']} paid and {playbook['losses']} rejected from {playbook['cases']} earlier appeals.")
        else:
            lines.append("- No earlier appeal was found for this payer and denial reason.")
        if playbook:
            for a in playbook["winning"]:
                lines.append(f"- Approach that worked: {a['label']} - {a['detail']} ({a['wins']} paid, {a['losses']} rejected)")
            for a in playbook["dead_ends"]:
                lines.append(f"- Approach that failed (avoid): {a['label']} - {a['detail']} ({a['losses']} rejected, never paid)")
            if playbook["docs"]:
                lines.append(
                    "- Documents in paid appeals: "
                    + "; ".join(f"{d['label']} ({d['in_wins']} of {d['of']} paid appeals)" for d in playbook["docs"])
                )
        if cases:
            lines.append("Earlier appeals (background only):")
            for c in cases:
                docs = ", ".join(data.doc_label(k) for k in c["doc_keys"])
                args = ", ".join(data.arg_info(k)["label"] for k in c["argument_keys"])
                fact = c["facts"][0] if c["facts"] else ""
                line = f"  - {c['case_id']} | {c['outcome']} | {data.fmt_date(c['appeal_date'])} | {c['service']} | argued: {args} | enclosed: {docs}"
                if fact and c.get("source") == "past":
                    line += f" | remembered fact: {fact[:240]}"
                lines.append(line)
        lines += [
            "",
            "Plan for this appeal (follow it exactly):",
            f"- Main argument: {plan['argument_label']} - {plan['argument_detail']}",
            "- Enclose: " + ", ".join(plan["docs"]),
        ]
        if playbook and playbook.get("fallback_used"):
            lines.append(
                "IMPORTANT: No earlier appeal for this payer and reason was paid. Present this argument as a fresh, well-supported request. Do not claim any win record."
            )
        if denial.get("reason_key") == "other":
            lines.append(
                "IMPORTANT: This denial reason is not a usual type. Do not say what the policy covers and do not describe what any enclosed document contains. Name the enclosures only. Keep to the facts in the payer's note and ask for a review."
            )
        lines += [
            "",
            f"Write the appeal letter now. 170 to 240 words. Address it to 'The Claims Grievance Officer, {payer}'. "
            "Reference the claim number, patient, and service. Explain the main argument. "
            "Answer the payer's note directly: use the exact facts in it (claim number, dates, reference numbers, amounts, names), reply to each point it raises, and say how the enclosed papers answer that point. Do not argue a point that the note does not raise. "
            "If memory gives a paid record on similar appeals, mention it briefly (for example: 'our similar appeals on this issue were paid in 2 of 3 cases'). "
            "List the enclosed documents. Ask the payer to reopen and reprocess the claim and pay the billed amount. "
            "Sign as 'Billing Team, Nova Clinic, Hyderabad'. Output the letter only.",
        ]
    else:
        lines += [
            "Memory is OFF. You have no past appeals, no playbook, and no record of earlier cases.",
            "Write a generic, polite appeal letter using only the denial details above. Answer the payer's note directly and use the exact facts in it (claim number, dates, reference numbers, amounts, names). Do not mention earlier appeals, past cases, any win record, or specific supporting proof. Do not say what the policy covers and do not describe what an enclosed document contains. Name the enclosures only. "
            "State that the clinic requests a review and reconsideration of the decision. List only two enclosures: Invoice and Policy copy. Do not propose a specific argument.",
            "",
            f"Write the appeal letter now. 170 to 210 words. Address it to 'The Claims Grievance Officer, {payer}'. "
            "Reference the claim number, patient, service, and billed amount. Sign as 'Billing Team, Nova Clinic, Hyderabad'. Output the letter only.",
        ]
    return "\n".join(lines)


def _template_letter(denial: dict, clinic: dict, memory_on: bool, playbook: dict | None, plan: dict) -> str:
    payer = clinic["payers"][denial["payer_key"]]
    claim = denial["claim_no"]
    patient = "the patient" if denial["patient"] == "New patient" else denial["patient"]
    billed = data.inr(denial["billed_amount"])
    head = (
        f"To,\nThe Claims Grievance Officer,\n{payer}\n\n"
        f"Subject: Appeal against denial of claim {claim} ({patient})\n\n"
        "Dear Sir or Madam,\n\n"
    )
    tail = "\n\nYours faithfully,\nBilling Team\nNova Clinic, Hyderabad"
    para1 = (
        f"We write to appeal the denial of claim {claim} for {patient} ({denial['service']}), "
        f"billed at {billed} and denied on {data.fmt_date(denial['denied_on'])}. "
        f"The stated reason for denial was: \"{denial['denial_text']}\""
    )
    if memory_on:
        paras = [para1, f"Our appeal is based on the following point: {plan['argument_detail']}"]
        if playbook and playbook.get("cases"):
            if playbook.get("wins"):
                paras.append(
                    f"In our earlier appeals with {payer} on this issue, this approach was paid in {playbook['wins']} of {playbook['cases']} cases."
                )
            else:
                paras.append(
                    f"We have not had a paid appeal with {payer} on this issue so far. We request a fresh review with the supporting documents enclosed."
                )
        paras.append("We enclose the following documents in support of this appeal: " + ", ".join(plan["docs"]) + ".")
        paras.append(f"We request you to reopen claim {claim} and process payment of {billed} at the earliest.")
        enclosures = ", ".join(plan["docs"])
    else:
        paras = [
            para1,
            "We request you to kindly review the denial and reconsider the decision. The claim relates to treatment given to the patient, and we believe it is valid for payment.",
            "We enclose the invoice and the policy copy for your reference. Please let us know if you need any more information.",
            f"We request you to review claim {claim} and process payment of {billed} at the earliest.",
        ]
        enclosures = "Invoice, Policy copy"
    return head + "\n\n".join(paras) + tail + f"\n\nEnclosures: {enclosures}"


def write_letter(denial: dict, clinic: dict, memory_on: bool, playbook: dict | None, cases: list[dict], plan: dict) -> tuple[str, str, str]:
    """Return (letter, writer, note). Falls back to a built-in template if Groq fails."""
    if config.llm_mode() == "groq":
        try:
            text = llm.chat(
                [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": _user_prompt(denial, clinic, memory_on, playbook, cases, plan)},
                ],
                max_tokens=1600,
                temperature=0.25,
            )
            text = _clean_letter(text)
            if len(text.split()) >= 60:
                return text, "groq", ""
            note = "The model reply was too short. Used the built-in template."
        except Exception as exc:
            note = f"The model call failed ({type(exc).__name__}). Used the built-in template."
        return _template_letter(denial, clinic, memory_on, playbook, plan), "template", note
    return _template_letter(denial, clinic, memory_on, playbook, plan), "template", ""


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------

def draft_appeal(denial: dict, memory_on: bool) -> dict:
    """Recall, build the playbook, and write the appeal draft."""
    clinic = data.load_clinic()
    bank = clinic["clinic"]["bank_id"]
    store = get_store()
    query = _recall_query(denial, clinic)

    cases: list[dict] = []
    playbook: dict | None = None
    if memory_on:
        results = _recall(store, bank, denial, query)
        cases = extract_cases(results, denial)
        playbook = build_playbook(cases, denial, clinic)

    plan = choose_plan(playbook, denial, clinic)
    letter, writer, note = write_letter(denial, clinic, memory_on, playbook, cases, plan)

    memories = [
        {
            "case_id": c["case_id"],
            "outcome": c["outcome"],
            "paid_amount": c["paid_amount"],
            "paid_display": data.inr(c["paid_amount"]) if c["outcome"] == "paid" else "",
            "appeal_date": c["appeal_date"],
            "appeal_date_display": data.fmt_date(c["appeal_date"]),
            "service": c["service"],
            "argument_label": ", ".join(data.arg_info(k)["label"] for k in c["argument_keys"]) or "General request",
            "doc_labels": [data.doc_label(k) for k in c["doc_keys"]],
            "source": c["source"],
            "facts": c["facts"],
        }
        for c in cases
    ]

    return {
        "denial_id": denial["id"],
        "memory_on": memory_on,
        "memory_mode": store.name,
        "recall_query": query,
        "recall_tags": _tags_for(denial),
        "recalled_count": len(cases),
        "memories": memories,
        "playbook": playbook,
        "plan": plan,
        "letter": letter,
        "writer": writer,
        "writer_note": note,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def plan_for(denial: dict) -> dict:
    """Recompute the current best plan for a denial (used when saving an outcome)."""
    clinic = data.load_clinic()
    bank = clinic["clinic"]["bank_id"]
    store = get_store()
    results = _recall(store, bank, denial, _recall_query(denial, clinic))
    cases = extract_cases(results, denial)
    playbook = build_playbook(cases, denial, clinic)
    return choose_plan(playbook, denial, clinic)
