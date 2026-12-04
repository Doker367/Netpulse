from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import app
from app.routers import alerts as alerts_router
from app.services import notifications_svc
from app.services.helpdesk import service as helpdesk_service
from app.services.remote import watchdog_svc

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

NOW = datetime(2026, 12, 3, 20, 0, tzinfo=timezone.utc)


def test_alert_webhook_enqueues_helpdesk_event(monkeypatch):
    monkeypatch.setattr(alerts_router, "ALERTMANAGER_TOKEN", "tok")
    monkeypatch.setattr(notifications_svc, "notify_event", lambda *a, **k: None)
    captured = []

    def fake_emit(alert, **kwargs):
        captured.append(alert)
        return {"eventId": "evt-1", "inserted": True}

    monkeypatch.setattr(helpdesk_service, "emit_from_alert", fake_emit)
    client = TestClient(app)
    response = client.post(
        "/api/alerts/webhook",
        json={"alerts": [ALERT]},
        headers={"X-Alertmanager-Token": "tok"},
    )
    assert response.status_code == 200
    assert len(captured) == 1
    assert captured[0]["labels"]["alertname"] == "DeviceDown"


def test_alert_webhook_survives_helpdesk_failure(monkeypatch):
    monkeypatch.setattr(alerts_router, "ALERTMANAGER_TOKEN", "tok")
    monkeypatch.setattr(notifications_svc, "notify_event", lambda *a, **k: None)

    def explode(*args, **kwargs):
        raise RuntimeError("helpdesk caído")

    monkeypatch.setattr(helpdesk_service, "emit_from_alert", explode)
    client = TestClient(app)
    response = client.post(
        "/api/alerts/webhook",
        json={"alerts": [ALERT]},
        headers={"X-Alertmanager-Token": "tok"},
    )
    assert response.status_code == 200
    assert response.json()["delivered"] >= 1


def test_watchdog_stale_emits_site_event(monkeypatch):
    monkeypatch.setattr(notifications_svc, "notify_event", lambda *a, **k: None)
    captured = []
    monkeypatch.setattr(
        helpdesk_service,
        "emit_site_event",
        lambda kind, payload: captured.append((kind, payload)),
    )
    entry = {
        "site_id": "site-1",
        "collector_id": "datacenter",
        "last_seen_at": "2026-12-03T19:00:00+00:00",
        "fired_at": "2026-12-03T19:00:00+00:00",
        "reason": "no_contact",
    }
    watchdog_svc._notify_stale(entry, NOW)
    assert captured[0][0] == "stale"
    assert captured[0][1]["site_id"] == "site-1"


def test_watchdog_recovered_emits_site_event(monkeypatch):
    monkeypatch.setattr(notifications_svc, "notify_event", lambda *a, **k: None)
    captured = []
    monkeypatch.setattr(
        helpdesk_service,
        "emit_site_event",
        lambda kind, payload: captured.append((kind, payload)),
    )
    entry = {
        "site_id": "site-1",
        "collector_id": "datacenter",
        "fired_at": "2026-12-03T19:00:00+00:00",
    }
    watchdog_svc._notify_recovered(entry, NOW)
    assert captured[0][0] == "recovered"
    assert captured[0][1]["site_id"] == "site-1"
    assert captured[0][1]["fired_at"] == "2026-12-03T19:00:00+00:00"
