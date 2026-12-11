import csv
import io
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import BASE_DIR, get_settings
from app.database import get_ticket_stats, init_db, insert_ticket, list_tickets, update_ticket_reply
from app.models import (
    CATEGORIES,
    MAX_TICKET_CHARS,
    PRIORITIES,
    TEAMS,
    BatchTicketError,
    BatchTriageResponse,
    ReplyUpdateRequest,
    SingleTicketRequest,
    TicketRecord,
)
from app.triage import TriageConfigError, triage_ticket

STATIC_DIR = BASE_DIR / "static"
SAMPLE_CSV_PATH = BASE_DIR / "data" / "sample_tickets.csv"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Ticket Triage Assistant", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/health")
def health_check() -> dict:
    cfg = get_settings()
    has_key = bool(cfg.gemini_api_key and cfg.gemini_api_key != "your_gemini_api_key_here")
    return {
        "status": "ok",
        "model": cfg.gemini_model,
        "api_key_configured": has_key,
    }


@app.get("/api/tickets", response_model=list[TicketRecord])
def get_tickets(
    category: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    team: Optional[str] = Query(default=None),
) -> list[TicketRecord]:
    if category and category not in CATEGORIES:
        raise HTTPException(status_code=400, detail=f"Invalid category filter: {category}")
    if priority and priority not in PRIORITIES:
        raise HTTPException(status_code=400, detail=f"Invalid priority filter: {priority}")
    if team and team not in TEAMS:
        raise HTTPException(status_code=400, detail=f"Invalid team filter: {team}")
    return list_tickets(category=category, priority=priority, team=team)


@app.get("/api/stats")
def get_stats(
    category: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    team: Optional[str] = Query(default=None),
) -> dict:
    return get_ticket_stats(category=category, priority=priority, team=team)


@app.post("/api/tickets/triage", response_model=TicketRecord)
def triage_single_ticket(payload: SingleTicketRequest) -> TicketRecord:
    try:
        result = triage_ticket(subject=payload.subject, body=payload.body)
    except TriageConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    external_id = f"TKT-{uuid.uuid4().hex[:8].upper()}"
    return insert_ticket(
        external_id=external_id,
        subject=payload.subject,
        body=payload.body,
        triage=result,
        source="manual",
    )


def _process_csv_rows(rows: list[dict[str, str]], source: str) -> BatchTriageResponse:
    processed: list[TicketRecord] = []
    failed: list[BatchTicketError] = []

    for index, row in enumerate(rows, start=1):
        ext_id = (row.get("id") or f"ROW-{index}").strip()
        subject = (row.get("subject") or "").strip()
        body = (row.get("body") or "").strip()

        if not body:
            failed.append(
                BatchTicketError(
                    external_id=ext_id,
                    subject=subject,
                    error="Missing ticket body.",
                )
            )
            continue

        if len(subject) + len(body) > MAX_TICKET_CHARS:
            failed.append(
                BatchTicketError(
                    external_id=ext_id,
                    subject=subject,
                    error=f"Ticket exceeds {MAX_TICKET_CHARS} characters.",
                )
            )
            continue

        try:
            triage_result = triage_ticket(subject=subject, body=body)
            record = insert_ticket(
                external_id=ext_id,
                subject=subject,
                body=body,
                triage=triage_result,
                source=source,
            )
            processed.append(record)
        except TriageConfigError as exc:
            # Missing API key affects the whole batch; fail fast cleanly
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except Exception as exc:
            # One failed ticket must never stop a CSV batch
            failed.append(
                BatchTicketError(
                    external_id=ext_id,
                    subject=subject,
                    error=str(exc),
                )
            )

    return BatchTriageResponse(
        processed=processed,
        failed=failed,
        total=len(rows),
    )


def _parse_csv_bytes(raw_bytes: bytes) -> list[dict[str, str]]:
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV file must be UTF-8 encoded.") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV file is empty or missing headers.")

    normalized_fields = {f.strip().lower() for f in reader.fieldnames if f}
    required = {"id", "subject", "body"}
    missing = required - normalized_fields
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"CSV is missing required column(s): {', '.join(sorted(missing))}",
        )

    rows: list[dict[str, str]] = []
    for raw_row in reader:
        normalized_row = {
            (k.strip().lower() if k else ""): (v or "") for k, v in raw_row.items()
        }
        rows.append(normalized_row)
    return rows


@app.post("/api/tickets/upload-csv", response_model=BatchTriageResponse)
async def upload_csv(file: UploadFile = File(...)) -> BatchTriageResponse:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a .csv file.")

    raw_bytes = await file.read()
    rows = _parse_csv_bytes(raw_bytes)
    if not rows:
        raise HTTPException(status_code=400, detail="CSV file contains no ticket rows.")
    return _process_csv_rows(rows, source="csv")


@app.post("/api/tickets/load-sample", response_model=BatchTriageResponse)
def load_sample_tickets(limit: Optional[int] = Query(default=None, ge=1, le=35)) -> BatchTriageResponse:
    if not Path(SAMPLE_CSV_PATH).exists():
        raise HTTPException(status_code=404, detail="data/sample_tickets.csv not found.")

    raw_bytes = SAMPLE_CSV_PATH.read_bytes()
    rows = _parse_csv_bytes(raw_bytes)
    if limit is not None:
        rows = rows[:limit]
    return _process_csv_rows(rows, source="sample")


@app.patch("/api/tickets/{ticket_id}/reply", response_model=TicketRecord)
def edit_ticket_reply(ticket_id: int, payload: ReplyUpdateRequest) -> TicketRecord:
    updated = update_ticket_reply(ticket_id=ticket_id, reply=payload.reply)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found.")
    return updated
