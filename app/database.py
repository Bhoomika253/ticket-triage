import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from app.config import get_settings
from app.models import CATEGORIES, PRIORITIES, TicketRecord, TriageResult


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_db_path(db_path: Optional[Path] = None) -> Path:
    return db_path if db_path is not None else get_settings().database_path


@contextmanager
def get_connection(db_path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    path = get_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Optional[Path] = None) -> None:
    """Create the tickets table if it does not already exist."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                external_id TEXT NOT NULL,
                subject TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL,
                category TEXT NOT NULL,
                priority TEXT NOT NULL,
                sentiment TEXT NOT NULL,
                team TEXT NOT NULL,
                reply TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'manual',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


def _row_to_record(row: sqlite3.Row) -> TicketRecord:
    return TicketRecord(
        id=row["id"],
        external_id=row["external_id"],
        subject=row["subject"],
        body=row["body"],
        category=row["category"],
        priority=row["priority"],
        sentiment=row["sentiment"],
        team=row["team"],
        reply=row["reply"],
        source=row["source"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def insert_ticket(
    external_id: str,
    subject: str,
    body: str,
    triage: TriageResult,
    source: str = "manual",
    db_path: Optional[Path] = None,
) -> TicketRecord:
    """Persist a triaged ticket into SQLite and return the created record."""
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO tickets (
                external_id, subject, body, category, priority,
                sentiment, team, reply, source, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                external_id,
                subject,
                body,
                triage.category,
                triage.priority,
                triage.sentiment,
                triage.team,
                triage.reply,
                source,
                now,
                now,
            ),
        )
        row_id = cursor.lastrowid
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (row_id,)).fetchone()
        return _row_to_record(row)


def list_tickets(
    category: Optional[str] = None,
    priority: Optional[str] = None,
    team: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> list[TicketRecord]:
    """Return stored tickets ordered newest first, optionally filtered."""
    query = "SELECT * FROM tickets"
    clauses: list[str] = []
    params: list[str] = []

    if category:
        clauses.append("category = ?")
        params.append(category)
    if priority:
        clauses.append("priority = ?")
        params.append(priority)
    if team:
        clauses.append("team = ?")
        params.append(team)

    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY id DESC"

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        return [_row_to_record(r) for r in rows]


def update_ticket_reply(
    ticket_id: int,
    reply: str,
    db_path: Optional[Path] = None,
) -> Optional[TicketRecord]:
    """Update the drafted reply for an existing ticket."""
    now = _utc_now_iso()
    with get_connection(db_path) as conn:
        cursor = conn.execute(
            "UPDATE tickets SET reply = ?, updated_at = ? WHERE id = ?",
            (reply, now, ticket_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        return _row_to_record(row)


def get_ticket_stats(
    category: Optional[str] = None,
    priority: Optional[str] = None,
    team: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> dict:
    """Return aggregated counts by category and priority for Chart.js."""
    tickets = list_tickets(category=category, priority=priority, team=team, db_path=db_path)
    by_category = {c: 0 for c in CATEGORIES}
    by_priority = {p: 0 for p in PRIORITIES}
    for t in tickets:
        if t.category in by_category:
            by_category[t.category] += 1
        if t.priority in by_priority:
            by_priority[t.priority] += 1
    return {
        "total": len(tickets),
        "by_category": by_category,
        "by_priority": by_priority,
    }
