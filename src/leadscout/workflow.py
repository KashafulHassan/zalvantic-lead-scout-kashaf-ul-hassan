"""Week 8: lead pipeline as a FastAPI service with a human approval gate.

submit -> score -> (hot only) draft + critique -> WAIT FOR HUMAN -> approve -> outbox

Run from the repo root:
    python -m uvicorn workflow:app --app-dir src/leadscout
"""
import logging
import os
import re
import threading
import time
import uuid
from http.client import HTTPException as HttpProtocolError
from json import dumps
from pathlib import Path
from typing import Any, Optional
from urllib import error

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator

from critique import CRITIQUE_PROMPT
from llm_zero_shot import PROMPT as SCORE_PROMPT, parse_label_json
from proposal_generator import PROMPT as DRAFT_PROMPT, Proposal, ask
from schema import BudgetBand

ROOT = Path(__file__).resolve().parents[2]
OUTBOX = ROOT / "data" / "outbox"
LOG_FILE = ROOT / "logs" / "workflow.log"

LLM_TIMEOUT_S = 10
BACKOFF_S = (1, 4, 16)  # waits before retries 1, 2 and 3


# ---------- logging ----------

def setup_logging():
    logger = logging.getLogger("leadscout.workflow")
    if not logger.handlers:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        for handler in (logging.FileHandler(LOG_FILE, encoding="utf-8"),
                        logging.StreamHandler()):
            handler.setFormatter(fmt)
            logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


log = setup_logging()


def safe_error(exc):
    """One-line error text with any credential removed. Use for logs, storage and prompts."""
    text = f"{type(exc).__name__}: {exc}"
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if key:
        text = text.replace(key, "[REDACTED]")
    text = re.sub(r"gsk_\w+", "[REDACTED]", text)
    text = re.sub(r"Bearer\s+[^\s'\"]+", "Bearer [REDACTED]", text)
    return " ".join(text.split())[:1000]


# ---------- LLM calls: transport retries + validation retry ----------

def is_transient(exc):
    """429, timeouts and connection errors. Other HTTP errors (e.g. 401) are permanent."""
    cause = exc.__cause__  # ask() wraps HTTPError in a RuntimeError
    if isinstance(cause, error.HTTPError):
        return cause.code == 429
    return isinstance(exc, (OSError, HttpProtocolError))  # OSError covers URLError, TimeoutError


def is_validation_failure(exc):
    """The model replied, but not with JSON that satisfies the contract."""
    return (isinstance(exc, (ValueError, KeyError, TypeError))
            or "json_validate_failed" in str(exc))  # Groq's HTTP 400 for broken JSON output


def call_llm(prompt, lead_id, stage):
    """One logical LLM call: 10s timeout, up to 3 retries on transient errors."""
    for retry, wait in enumerate((*BACKOFF_S, None), start=1):
        try:
            return ask(prompt, timeout=LLM_TIMEOUT_S)
        except Exception as exc:
            if wait is None or not is_transient(exc):
                raise
            log.warning("retry lead_id=%s stage=%s retry=%d/%d wait=%ds error=%s",
                        lead_id, stage, retry, len(BACKOFF_S), wait, safe_error(exc))
            time.sleep(wait)


def call_validated(prompt, parse, lead_id, stage):
    """Call the LLM and validate with parse(); one retry with the error fed back."""
    try:
        return parse(call_llm(prompt, lead_id, stage))
    except Exception as exc:
        if not is_validation_failure(exc):
            raise
        err = safe_error(exc)
    log.warning("retry lead_id=%s stage=%s reason=validation retry=1/1 error=%s",
                lead_id, stage, err)
    return parse(call_llm(
        f"{prompt}\n\nYour previous JSON failed validation: {err}. "
        "Fix it and return JSON only.", lead_id, stage))


def score_lead(lead_text, lead_id):
    return call_validated(SCORE_PROMPT.format(lead=lead_text),
                          lambda raw: parse_label_json(dumps(raw)), lead_id, "scoring")


def draft_proposal(lead_text, lead_id):
    """Week-6 draft, then the week-7 critique pass. Returns (proposal, critique)."""
    lead_text = f"lead_id: {lead_id} | {lead_text}"

    def to_proposal(raw):
        return Proposal(**{**raw, "lead_id": lead_id}).model_dump(mode="json")

    draft = call_validated(DRAFT_PROMPT.format(lead=lead_text), to_proposal,
                           lead_id, "drafting")
    return call_validated(
        CRITIQUE_PROMPT.format(lead=lead_text, draft=dumps(draft)),
        lambda raw: (to_proposal(raw["revised"]), raw.get("critique")),
        lead_id, "critique")


# ---------- API ----------

class SubmitRequest(BaseModel):
    need: str = Field(min_length=1, max_length=5000)
    budget_band: BudgetBand
    timeline_weeks: Optional[int] = Field(None, ge=1, le=52)

    @field_validator("need")
    @classmethod
    def not_blank(cls, v):
        if not v.strip():
            raise ValueError("need must not be blank")
        return v.strip()


class ApprovalRequest(BaseModel):
    approved: bool
    edited_fields: Optional[dict[str, Any]] = None


app = FastAPI(title="Lead Scout workflow")
runs: dict[str, dict] = {}  # in memory: lost on restart, single process only
decision_lock = threading.Lock()  # two simultaneous approvals must not both send


def get_run(lead_id):
    if lead_id not in runs:
        raise HTTPException(404, f"unknown lead_id {lead_id}")
    return runs[lead_id]


@app.post("/submit")
def submit(body: SubmitRequest):
    lead_id = f"live-{uuid.uuid4().hex[:8]}"
    run = {
        "lead_id": lead_id,
        "status": "received",
        "need": body.need,
        "budget_band": body.budget_band.value,
        "timeline_weeks": body.timeline_weeks,
        "temperature": None,
        "service_fit": None,
        "proposal": None,
        "critique": None,
        "error": None,
        "outbox_file": None,
        "review_url": f"/review/{lead_id}",
    }
    runs[lead_id] = run
    log.info("received lead_id=%s", lead_id)

    stage = "scoring"
    try:
        lead_text = (f"need: {run['need']} | budget: {run['budget_band']} | "
                     f"timeline_weeks: {run['timeline_weeks']}")
        run.update(score_lead(lead_text, lead_id))
        run["status"] = "scored"
        log.info("scored lead_id=%s temperature=%s service_fit=%s",
                 lead_id, run["temperature"], run["service_fit"])

        if run["temperature"] != "hot":
            run["status"] = "rejected"
            log.info("rejected lead_id=%s reason=not_hot", lead_id)
            return run

        stage = "drafting"
        run["proposal"], run["critique"] = draft_proposal(lead_text, lead_id)
        log.info("drafted lead_id=%s", lead_id)
        run["status"] = "awaiting_approval"
        log.info("awaiting approval lead_id=%s", lead_id)
    except Exception as exc:  # the API must stay up whatever the LLM does
        run["error"] = f"{stage} failed: {safe_error(exc)}"
        run["status"] = "failed"
        log.error("failed lead_id=%s stage=%s error=%s", lead_id, stage, safe_error(exc))
    return run


@app.get("/review/{lead_id}")
def review(lead_id: str):
    return get_run(lead_id)


@app.post("/approve/{lead_id}")
def approve(lead_id: str, body: ApprovalRequest):
    run = get_run(lead_id)
    with decision_lock:
        if run["status"] != "awaiting_approval":
            raise HTTPException(
                409, f"lead is '{run['status']}', only 'awaiting_approval' can be decided")

        if not body.approved:
            run["status"] = "rejected"
            log.info("rejected lead_id=%s reason=human", lead_id)
            return run

        proposal = apply_edits(run["proposal"], body.edited_fields or {})
        log.info("approved lead_id=%s edited=%s", lead_id, sorted(body.edited_fields or {}))
        try:
            path = send(run, proposal)
        except OSError as exc:  # nothing was sent, so leave it open for another try
            log.error("failed lead_id=%s stage=sending error=%s", lead_id, safe_error(exc))
            raise HTTPException(
                500, "could not write to the outbox; still awaiting approval") from exc
        run.update(proposal=proposal, status="approved",
                   outbox_file=path.relative_to(ROOT).as_posix())
        log.info("sent lead_id=%s file=%s", lead_id, run["outbox_file"])
        return run


def apply_edits(proposal, edits):
    """Human edits go through the same Proposal contract as the model's output."""
    not_editable = sorted(set(edits) - (set(Proposal.model_fields) - {"lead_id"}))
    if not_editable:
        raise HTTPException(422, f"fields cannot be edited: {not_editable}")
    try:
        return Proposal(**{**proposal, **edits}).model_dump(mode="json")
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_url=False, include_context=False,
                                            include_input=False)) from exc


def send(run, proposal):
    """Stand-in for email: write the approved summary to data/outbox/."""
    low, high = proposal["price_range_pkr"]
    OUTBOX.mkdir(parents=True, exist_ok=True)
    path = OUTBOX / f"{run['lead_id']}_summary.md"
    path.write_text(
        f"# {proposal['title']}\n\n"
        f"- **Lead:** {run['lead_id']}\n"
        f"- **Need:** {' '.join(run['need'].split())}\n"
        f"- **Temperature:** {run['temperature']}\n"
        f"- **Service fit:** {proposal['service_fit']}\n"
        f"- **Timeline:** {proposal['timeline_weeks']} weeks\n"
        f"- **Price range:** PKR {low:,} - {high:,}\n"
        f"- **Next step:** {proposal['next_step']}\n",
        encoding="utf-8")
    return path
