import sqlite3
import time

from app.services.helpdesk import contract, outbox

ALERT = {
    "status": "firing",
    "startsAt": "2026-12-03T14:20:00-06:00",
    "endsAt": "0001-01-01T00:00:00Z",
    "fingerprint": "abc123",
    "labels": {
        "alertname": "DeviceDown",
        "severity": "critical",
        "device_id": "ctd-10",
        "team": "netops",
    },
    "annotations": {"summary": "Dispositivo ctd-10 no responde", "description": "No responde"},
}

DEVICE = {
    "id": "ctd-10",
    "hostname": "10.148.0.10",
    "type": "switch",
    "group": "Datacenter",
    "driver": "alcatel_aos",
    "protocol": "snmp",
}


def _event():
    evt = contract.build_alert_event(ALERT, device=DEVICE)
    assert evt is not None
    return evt


def test_enqueue_is_idempotent(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _event()
    assert outbox.enqueue(evt, db_path=db) is True
    assert outbox.enqueue(evt, db_path=db) is False
    assert outbox.counts(db_path=db)["pending"] == 1


def test_claim_pending_marks_sending(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _event()
    outbox.enqueue(evt, db_path=db)
    rows = outbox.claim_pending(db_path=db)
    assert len(rows) == 1
    assert rows[0]["event_id"] == evt.eventId
    assert rows[0]["payload"]
    assert outbox.get(evt.eventId, db_path=db)["status"] == "sending"
    assert outbox.claim_pending(db_path=db) == []


def test_mark_sent(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _event()
    outbox.enqueue(evt, db_path=db)
    outbox.claim_pending(db_path=db)
    outbox.mark_sent(evt.eventId, 202, db_path=db)
    row = outbox.get(evt.eventId, db_path=db)
    assert row["status"] == "sent"
    assert row["response_status"] == 202
    assert row["sent_at"]


def test_mark_retry(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _event()
    outbox.enqueue(evt, db_path=db)
    outbox.claim_pending(db_path=db)
    next_at = time.time() + 10
    outbox.mark_retry(evt.eventId, 1, next_at, "timeout", 503, db_path=db)
    row = outbox.get(evt.eventId, db_path=db)
    assert row["status"] == "pending"
    assert row["attempts"] == 1
    assert row["next_attempt_at"] == next_at
    assert row["last_error"] == "timeout"


def test_mark_dead(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _event()
    outbox.enqueue(evt, db_path=db)
    outbox.claim_pending(db_path=db)
    outbox.mark_dead(evt.eventId, "422", 422, db_path=db)
    row = outbox.get(evt.eventId, db_path=db)
    assert row["status"] == "dead"
    assert row["last_error"] == "422"
    assert row["response_status"] == 422


def test_list_events_filters_by_device(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _event()
    outbox.enqueue(evt, db_path=db)
    assert len(outbox.list_events(device_external_id="ctd-10", db_path=db)) == 1
    assert outbox.list_events(device_external_id="otro", db_path=db) == []


def test_get_missing_returns_none(tmp_path):
    db = tmp_path / "outbox.db"
    assert outbox.get("no-existe", db_path=db) is None


def test_purge_removes_old_sent(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _event()
    outbox.enqueue(evt, db_path=db)
    outbox.claim_pending(db_path=db)
    outbox.mark_sent(evt.eventId, 200, db_path=db)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "UPDATE helpdesk_events SET created_at = ? WHERE event_id = ?",
            ("2020-01-01T00:00:00+00:00", evt.eventId),
        )
        conn.commit()
    assert outbox.purge(30, db_path=db) == 1
    assert outbox.get(evt.eventId, db_path=db) is None


def test_reset_stale_sending(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _event()
    outbox.enqueue(evt, db_path=db)
    outbox.claim_pending(db_path=db)
    with sqlite3.connect(db) as conn:
        conn.execute(
            "UPDATE helpdesk_events SET updated_at = ? WHERE event_id = ?",
            ("2020-01-01T00:00:00+00:00", evt.eventId),
        )
        conn.commit()
    assert outbox.reset_stale_sending(300, db_path=db) == 1
    assert outbox.get(evt.eventId, db_path=db)["status"] == "pending"
