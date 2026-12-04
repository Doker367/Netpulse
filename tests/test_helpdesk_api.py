from fastapi.testclient import TestClient

from app.core.security import create_access_token
from app.main import app
from app.services import device_health, inventory_svc, metrics_history_svc
from app.services.helpdesk import outbox

VIEWER = {"Authorization": "Bearer " + create_access_token({"sub": "viewer", "role": "viewer"})}

DEVICE = {
    "id": "ctd-10",
    "hostname": "10.148.0.10",
    "type": "switch",
    "group": "Datacenter",
    "driver": "alcatel_aos",
    "protocol": "snmp",
    "community": "NpSnmp2026v5",
    "username": "admin",
    "password": "secret",
    "tags": ["alcatel"],
    "description": "Switch 10",
}


def _client():
    return TestClient(app)


def test_auth_required():
    assert _client().get("/api/integrations/netpulse/v1/health").status_code in (401, 403)


def test_health_ok(monkeypatch):
    monkeypatch.setattr(
        outbox,
        "counts",
        lambda db_path=None: {"pending": 1, "sending": 0, "sent": 2, "dead": 0, "total": 3},
    )
    response = _client().get("/api/integrations/netpulse/v1/health", headers=VIEWER)
    assert response.status_code == 200
    body = response.json()
    assert body["outbox"]["pending"] == 1
    assert "secret" not in response.text.lower()


def test_devices_excludes_secrets(monkeypatch):
    monkeypatch.setattr(inventory_svc, "list_devices", lambda: [DEVICE])
    response = _client().get("/api/integrations/netpulse/v1/devices", headers=VIEWER)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["externalId"] == "ctd-10"
    assert "community" not in response.text
    assert "password" not in response.text


def test_device_404(monkeypatch):
    monkeypatch.setattr(inventory_svc, "get_device", lambda device_id: None)
    response = _client().get("/api/integrations/netpulse/v1/devices/nope", headers=VIEWER)
    assert response.status_code == 404


def test_status_uses_health(monkeypatch):
    monkeypatch.setattr(inventory_svc, "get_device", lambda device_id: DEVICE)

    async def fake_collect(devices, simple=False):
        return {
            "ctd-10": {
                "online": True,
                "latency_ms": 1.2,
                "checked_at": "2026-12-03T20:00:00+00:00",
                "stale": False,
            }
        }

    monkeypatch.setattr(device_health, "collect", fake_collect)
    response = _client().get(
        "/api/integrations/netpulse/v1/devices/ctd-10/status", headers=VIEWER
    )
    assert response.status_code == 200
    body = response.json()
    assert body["online"] is True
    assert body["latencyMs"] == 1.2
    assert body["checkedAt"] == "2026-12-03T20:00:00+00:00"


def test_metrics_uses_history(monkeypatch):
    monkeypatch.setattr(inventory_svc, "get_device", lambda device_id: DEVICE)
    monkeypatch.setattr(
        metrics_history_svc,
        "device_series",
        lambda device_id, hours=6: [{"ts": 1, "cpu": 10.0}],
    )
    response = _client().get(
        "/api/integrations/netpulse/v1/devices/ctd-10/metrics?hours=1", headers=VIEWER
    )
    assert response.status_code == 200
    body = response.json()
    assert body["latest"]["cpu"] == 10.0
    assert len(body["samples"]) == 1


def test_events_uses_outbox(monkeypatch):
    monkeypatch.setattr(
        outbox,
        "list_events",
        lambda device_external_id=None, limit=50, before=None, db_path=None: [
            {
                "event_id": "evt-1",
                "event_type": "device.down",
                "state": "active",
                "severity": "critical",
                "occurred_at": "2026-12-03T20:00:00+00:00",
                "incident_key": "netpulse:ctd-10:device.down",
                "status": "sent",
                "attempts": 0,
                "created_at": "2026-12-03T20:00:01+00:00",
                "sent_at": "2026-12-03T20:00:02+00:00",
            }
        ],
    )
    response = _client().get(
        "/api/integrations/netpulse/v1/devices/ctd-10/events", headers=VIEWER
    )
    assert response.status_code == 200
    assert response.json()["items"][0]["eventId"] == "evt-1"


def test_event_detail_404(monkeypatch):
    monkeypatch.setattr(outbox, "get", lambda event_id, db_path=None: None)
    response = _client().get("/api/integrations/netpulse/v1/events/nope", headers=VIEWER)
    assert response.status_code == 404
