"""AppealDesk web server."""

from __future__ import annotations

import traceback
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agent, config, data, seed
from .memory import get_store


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.memory_error = None
    try:
        info = seed.seed_memory(force=False, log=lambda msg: print(msg, flush=True))
        print("[appealdesk] startup seed:", info, flush=True)
    except Exception as exc:  # keep serving; /api/status reports the problem
        app.state.memory_error = f"{type(exc).__name__}: {exc}"
        print("[appealdesk] startup seed failed:", app.state.memory_error, flush=True)
        traceback.print_exc()
    yield


app = FastAPI(title="AppealDesk", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")


class DraftRequest(BaseModel):
    memory: bool = True


class OutcomeRequest(BaseModel):
    result: str
    paid_amount: int | None = None


class AddDenialRequest(BaseModel):
    note: str
    payer_key: str
    reason_key: str = "auto"
    patient: str = ""
    service: str = ""
    billed_amount: int | None = None


def _fail(exc: Exception, prefix: str) -> HTTPException:
    traceback.print_exc()
    return HTTPException(status_code=503, detail=f"{prefix}: {type(exc).__name__}: {exc}")


@app.get("/")
def index():
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/api/status")
def api_status():
    clinic = data.load_clinic()["clinic"]
    mode = config.memory_mode()
    llm_mode = config.llm_mode()
    return {
        "app": "AppealDesk",
        "clinic": clinic,
        "memory_mode": mode,
        "memory_label": "Hindsight Cloud" if mode == "hindsight" else "Local fallback",
        "memory_error": getattr(app.state, "memory_error", None),
        "bank_id": clinic["bank_id"],
        "past_appeals": len(data.load_clinic()["past_appeals"]),
        "llm_mode": llm_mode,
        "model": config.GROQ_MODEL if llm_mode == "groq" else "Built-in template",
    }


@app.get("/api/denials")
def api_denials():
    state = data.load_state()
    return {
        "denials": data.list_denials_public(state),
        "stats": data.stats(state),
    }


@app.post("/api/denials")
def api_add_denial(req: AddDenialRequest):
    note = (req.note or "").strip()
    if len(note) < 12:
        raise HTTPException(status_code=400, detail="Paste the payer's denial note. It is too short.")
    if len(note) > 4000:
        raise HTTPException(status_code=400, detail="The denial note is too long. Keep it under 4000 characters.")
    clinic = data.load_clinic()
    if req.payer_key not in clinic["payers"]:
        raise HTTPException(status_code=400, detail="Pick a payer from the list.")
    requested = (req.reason_key or "auto").strip().lower()
    if requested == "auto" or not requested:
        reason_key = data.detect_reason_key(note)
        auto = True
    elif requested in clinic["reasons"]:
        reason_key = requested
        auto = False
    else:
        raise HTTPException(status_code=400, detail="Pick a reason from the list, or let the app read it from the note.")
    if req.billed_amount is not None and (req.billed_amount < 0 or req.billed_amount > 100000000):
        raise HTTPException(status_code=400, detail="Billed amount looks wrong.")
    denial = data.add_custom_denial(
        note,
        payer_key=req.payer_key,
        reason_key=reason_key,
        patient=req.patient,
        service=req.service,
        billed_amount=req.billed_amount,
    )
    state = data.load_state()
    r = data.reason_info(reason_key)
    return {
        "ok": True,
        "denial": data.denial_public(denial, state),
        "reason_key": reason_key,
        "reason": r["label"],
        "auto_detected": auto,
    }


@app.post("/api/denials/{denial_id}/draft")
def api_draft(denial_id: str, req: DraftRequest):
    denial = data.denial_by_id(denial_id)
    if not denial:
        raise HTTPException(status_code=404, detail="Denial not found.")
    try:
        return agent.draft_appeal(denial, memory_on=req.memory)
    except Exception as exc:
        raise _fail(exc, "Memory or model call failed")


@app.post("/api/denials/{denial_id}/outcome")
def api_outcome(denial_id: str, req: OutcomeRequest):
    denial = data.denial_by_id(denial_id)
    if not denial:
        raise HTTPException(status_code=404, detail="Denial not found.")
    result = (req.result or "").strip().lower()
    if result not in ("paid", "rejected"):
        raise HTTPException(status_code=400, detail="result must be 'paid' or 'rejected'.")
    state = data.load_state()
    if denial_id in state["outcomes"]:
        raise HTTPException(status_code=409, detail="This denial already has a recorded result. Use Reset demo to run it again.")

    billed = int(denial["billed_amount"])
    paid_amount = billed if result == "paid" else 0
    if result == "paid" and req.paid_amount is not None:
        paid_amount = int(req.paid_amount)
        if paid_amount < 0 or paid_amount > billed * 2:
            raise HTTPException(status_code=400, detail="Paid amount looks wrong.")

    try:
        plan = agent.plan_for(denial)
        item = data.live_memory_item(denial, plan, result, paid_amount)
        store = get_store()
        bank = data.load_clinic()["clinic"]["bank_id"]
        store.retain(
            bank,
            item["content"],
            timestamp=item["timestamp"],
            context=item["context"],
            document_id=item["document_id"],
            metadata=item["metadata"],
            tags=item["tags"],
        )
    except Exception as exc:
        raise _fail(exc, "Could not save the result to memory")

    state["outcomes"][denial_id] = {
        "result": result,
        "paid_amount": paid_amount,
        "argument_key": plan.get("argument_key"),
        "argument_label": plan.get("argument_label"),
        "doc_keys": plan.get("doc_keys", []),
        "resolved_at": datetime.now(timezone.utc).isoformat(),
    }
    data.save_state(state)
    saved = "paid" if result == "paid" else "rejected"
    return {
        "ok": True,
        "denial": data.denial_public(denial, state),
        "stats": data.stats(state),
        "message": f"Outcome saved to memory: {saved}. The next recall uses it.",
        "memory_mode": store.name,
    }


@app.post("/api/reset")
def api_reset():
    try:
        info = seed.seed_memory(force=True, log=lambda msg: print(msg, flush=True))
        app.state.memory_error = None
    except Exception as exc:
        raise _fail(exc, "Reset failed")
    return {"ok": True, **info}
