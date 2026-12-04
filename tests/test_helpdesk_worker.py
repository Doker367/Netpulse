import time

from app.services.helpdesk import config, contract, outbox, worker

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


class FakeSender:
    def __init__(self, results):
        self.results = list(results)
        self.sent = []

    def send(self, event, body):
        self.sent.append((event, body))
        return self.results.pop(0)


def _result(ok, retryable, status_code=None, error=None):
    from app.services.helpdesk.sender import SendResult

    return SendResult(ok=ok, retryable=retryable, status_code=status_code, error=error)


def _event():
    evt = contract.build_alert_event(ALERT, device=DEVICE)
    assert evt is not None
    return evt


def _enqueue(db):
    evt = _event()
    assert outbox.enqueue(evt, db_path=db)
    return evt


def test_run_once_success(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _enqueue(db)
    sender = FakeSender([_result(True, False, 202)])
    w = worker.HelpdeskWorker(sender=sender, db_path=db)
    result = w.run_once()
    assert result["sent"] == 1
    assert outbox.get(evt.eventId, db_path=db)["status"] == "sent"
    assert sender.sent[0][0]["eventId"] == evt.eventId


def test_run_once_retryable_503(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _enqueue(db)
    sender = FakeSender([_result(False, True, 503, "unavailable")])
    w = worker.HelpdeskWorker(sender=sender, db_path=db, max_attempts=3, retry_base_s=5)
    now = time.time()
    result = w.run_once(now=now)
    row = outbox.get(evt.eventId, db_path=db)
    assert result["retried"] == 1
    assert row["status"] == "pending"
    assert row["attempts"] == 1
    assert row["next_attempt_at"] > now


def test_run_once_non_retryable_is_dead(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _enqueue(db)
    sender = FakeSender([_result(False, False, 422, "invalid")])
    w = worker.HelpdeskWorker(sender=sender, db_path=db)
    result = w.run_once()
    assert result["dead"] == 1
    assert outbox.get(evt.eventId, db_path=db)["status"] == "dead"


def test_run_once_exhausts_attempts(tmp_path):
    db = tmp_path / "outbox.db"
    evt = _enqueue(db)
    sender = FakeSender([
        _result(False, True, 503, "unavailable"),
        _result(False, True, 503, "unavailable"),
    ])
    w = worker.HelpdeskWorker(sender=sender, db_path=db, max_attempts=2, retry_base_s=1)
    first = w.run_once(now=time.time())
    assert first["retried"] == 1
    row = outbox.get(evt.eventId, db_path=db)
    second = w.run_once(now=row["next_attempt_at"])
    assert second["dead"] == 1
    assert outbox.get(evt.eventId, db_path=db)["status"] == "dead"


def test_start_disabled(monkeypatch):
    monkeypatch.setattr(config, "ENABLED", False)
    w = worker.HelpdeskWorker()
    assert w.start() is False


def test_run_once_without_events(tmp_path):
    w = worker.HelpdeskWorker(sender=FakeSender([]), db_path=tmp_path / "outbox.db")
    assert w.run_once() == {"claimed": 0, "sent": 0, "retried": 0, "dead": 0}
