"""NetPulse — Outbox persistente para eventos de HelpDesk.

SQLite local, sin dependencias externas. Guarda el payload exacto que se
firma para que un reintento envíe los mismos bytes.
"""

import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from app.services.helpdesk import config, contract

_SCHEMA = """
CREATE TABLE IF NOT EXISTS helpdesk_events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    state TEXT NOT NULL,
    severity TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    device_external_id TEXT NOT NULL,
    incident_key TEXT NOT NULL,
    payload TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL,
    last_error TEXT,
    response_status INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sent_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_helpdesk_events_pending
    ON helpdesk_events(status, next_attempt_at);
CREATE INDEX IF NOT EXISTS idx_helpdesk_events_device
    ON helpdesk_events(device_external_id, created_at);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _path(db_path: Path | None) -> Path:
    return Path(db_path) if db_path is not None else config.DB_PATH


def _connect(db_path: Path | None) -> sqlite3.Connection:
    path = _path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db(db_path: Path | None = None) -> None:
    with _connect(db_path) as conn:
        conn.executescript(_SCHEMA)


def enqueue(event: contract.NetpulseEvent, body: bytes | None = None, db_path: Path | None = None) -> bool:
    """Inserta un evento. Devuelve False si el eventId ya existía."""
    init_db(db_path)
    raw = body if body is not None else contract.canonical_json(event)
    payload = raw.decode("utf-8")
    now = _now_iso()
    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO helpdesk_events
              (event_id, event_type, state, severity, occurred_at,
               device_external_id, incident_key, payload, payload_sha256,
               status, attempts, next_attempt_at, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?, 'pending', 0, ?, ?, ?)
            """,
            (
                event.eventId,
                event.eventType,
                event.state,
                event.severity,
                event.occurredAt,
                event.device.externalId,
                event.correlation.incidentKey,
                payload,
                contract.payload_sha256(raw),
                time.time(),
                now,
                now,
            ),
        )
        conn.commit()
        return cur.rowcount == 1


def claim_pending(
    now: float | None = None,
    limit: int = 10,
    db_path: Path | None = None,
) -> list[dict]:
    """Toma hasta ``limit`` eventos pendientes y los marca ``sending``."""
    init_db(db_path)
    current = time.time() if now is None else now
    with _connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        rows = conn.execute(
            """
            SELECT * FROM helpdesk_events
            WHERE status = 'pending' AND next_attempt_at <= ?
            ORDER BY next_attempt_at ASC, created_at ASC
            LIMIT ?
            """,
            (current, max(1, int(limit))),
        ).fetchall()
        if rows:
            ids = [row["event_id"] for row in rows]
            placeholders = ",".join("?" for _ in ids)
            conn.execute(
                f"UPDATE helpdesk_events SET status = 'sending', updated_at = ? "
                f"WHERE event_id IN ({placeholders})",
                (_now_iso(), *ids),
            )
        conn.commit()
        return [dict(row) for row in rows]


def mark_sent(event_id: str, response_status: int, db_path: Path | None = None) -> None:
    init_db(db_path)
    now = _now_iso()
    with _connect(db_path) as conn:
        conn.execute(
            """
            UPDATE helpdesk_events
            SET status = 'sent', response_status = ?, sent_at = ?, updated_at = ?,
                last_error = NULL
            WHERE event_id = ?
            """,
            (response_status, now, now, event_id),
        )
        conn.commit()


def mark_retry(
    event_id: str,
    attempts: int,
    next_attempt_at: float,
    error: str,
    response_status: int | None,
    db_path: Path | None = None,
) -> None:
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            """
            UPDATE helpdesk_events
            SET status = 'pending', attempts = ?, next_attempt_at = ?,
                last_error = ?, response_status = ?, updated_at = ?
            WHERE event_id = ?
            """,
            (attempts, next_attempt_at, error[:500], response_status, _now_iso(), event_id),
        )
        conn.commit()


def mark_dead(
    event_id: str,
    error: str,
    response_status: int | None,
    db_path: Path | None = None,
) -> None:
    init_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            """
            UPDATE helpdesk_events
            SET status = 'dead', last_error = ?, response_status = ?, updated_at = ?
            WHERE event_id = ?
            """,
            (error[:500], response_status, _now_iso(), event_id),
        )
        conn.commit()


def get(event_id: str, db_path: Path | None = None) -> dict | None:
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM helpdesk_events WHERE event_id = ?", (event_id,)
        ).fetchone()
        return dict(row) if row else None


def list_events(
    device_external_id: str | None = None,
    limit: int = 50,
    before: str | None = None,
    db_path: Path | None = None,
) -> list[dict]:
    init_db(db_path)
    clauses = []
    params: list = []
    if device_external_id:
        clauses.append("device_external_id = ?")
        params.append(device_external_id)
    if before:
        clauses.append("created_at < ?")
        params.append(before)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(max(1, min(int(limit), 200)))
    with _connect(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM helpdesk_events {where} "
            "ORDER BY created_at DESC, event_id DESC LIMIT ?",
            params,
        ).fetchall()
        return [dict(row) for row in rows]


def counts(db_path: Path | None = None) -> dict[str, int]:
    init_db(db_path)
    result = {"pending": 0, "sending": 0, "sent": 0, "dead": 0, "total": 0}
    with _connect(db_path) as conn:
        for row in conn.execute(
            "SELECT status, COUNT(*) AS n FROM helpdesk_events GROUP BY status"
        ):
            result[str(row["status"])] = int(row["n"])
            result["total"] += int(row["n"])
    return result


def purge(retention_days: int, db_path: Path | None = None) -> int:
    """Borra eventos terminales más antiguos que la retención."""
    init_db(db_path)
    cutoff = datetime.fromtimestamp(
        time.time() - max(1, int(retention_days)) * 86400, tz=timezone.utc
    ).isoformat()
    with _connect(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM helpdesk_events "
            "WHERE status IN ('sent', 'dead') AND julianday(created_at) < julianday(?)",
            (cutoff,),
        )
        conn.commit()
        return int(cur.rowcount)


def reset_stale_sending(older_than_s: int = 300, db_path: Path | None = None) -> int:
    """Devuelve a ``pending`` los envíos que quedaron colgados."""
    init_db(db_path)
    cutoff = datetime.fromtimestamp(
        time.time() - max(0, int(older_than_s)), tz=timezone.utc
    ).isoformat()
    with _connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE helpdesk_events SET status = 'pending', updated_at = ? "
            "WHERE status = 'sending' AND julianday(updated_at) < julianday(?)",
            (_now_iso(), cutoff),
        )
        conn.commit()
        return int(cur.rowcount)
