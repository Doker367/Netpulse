from app.services.helpdesk import contract, mapping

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
    "annotations": {
        "summary": "Dispositivo ctd-10 no responde",
        "description": "El dispositivo no responde desde hace 5 minutos",
    },
}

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
}


def test_event_id_is_deterministic_and_state_scoped():
    a = contract.deterministic_event_id("device.down", "ctd-10", "active", ALERT["startsAt"])
    b = contract.deterministic_event_id("device.down", "ctd-10", "active", ALERT["startsAt"])
    c = contract.deterministic_event_id("device.down", "ctd-10", "recovered", ALERT["startsAt"])
    assert a == b
    assert a.startswith("evt-")
    assert len(a) == 36
    assert a != c


def test_build_alert_event_device_down_snapshot():
    evt = contract.build_alert_event(ALERT, device=DEVICE)
    assert evt is not None
    assert evt.eventType == "device.down"
    assert evt.state == "active"
    assert evt.severity == "critical"
    assert evt.device.externalId == "ctd-10"
    assert evt.device.ipAddress == "10.148.0.10"
    assert evt.device.site == "Datacenter"
    assert evt.correlation.incidentKey == "netpulse:ctd-10:device.down"
    assert evt.correlation.relatedEventId is None
    assert evt.details.alertName == "DeviceDown"
    assert evt.details.protocol == "SNMP"
    dumped = evt.model_dump()
    assert "community" not in str(dumped)
    assert "password" not in str(dumped)


def test_build_alert_event_recovered_links_related_event():
    resolved = {**ALERT, "status": "resolved", "endsAt": "2026-12-03T14:40:00-06:00"}
    evt = contract.build_alert_event(resolved, device=DEVICE)
    assert evt is not None
    assert evt.eventType == "device.recovered"
    assert evt.state == "recovered"
    assert evt.severity == "info"
    assert evt.correlation.incidentKey == "netpulse:ctd-10:device.down"
    assert evt.correlation.relatedEventId == contract.deterministic_event_id(
        "device.down", "ctd-10", "active", ALERT["startsAt"]
    )


def test_high_cpu_resolved_keeps_event_type_and_state():
    alert = {
        **ALERT,
        "status": "resolved",
        "endsAt": "2026-12-03T15:00:00-06:00",
        "labels": {**ALERT["labels"], "alertname": "DeviceHighCpu", "severity": "warning"},
    }
    evt = contract.build_alert_event(alert, device=DEVICE)
    assert evt is not None
    assert evt.eventType == "high.cpu"
    assert evt.state == "recovered"
    assert evt.correlation.incidentKey == "netpulse:ctd-10:high.cpu"


def test_unmapped_alert_returns_none():
    alert = {**ALERT, "labels": {**ALERT["labels"], "alertname": "HostHighCpu"}}
    assert contract.build_alert_event(alert, device=DEVICE) is None


def test_security_alert_uses_service_ci():
    alert = {
        **ALERT,
        "labels": {**ALERT["labels"], "alertname": "BruteForceAttempt", "device_id": ""},
    }
    evt = contract.build_alert_event(alert)
    assert evt is not None
    assert evt.eventType == "security.alert"
    assert evt.device.externalId == "netpulse-api"
    assert evt.device.type == "service"


def test_canonical_json_is_stable_and_hashed():
    evt = contract.build_alert_event(ALERT, device=DEVICE)
    body1 = contract.canonical_json(evt)
    body2 = contract.canonical_json(evt)
    assert body1 == body2
    assert b", " not in body1
    assert b'": ' not in body1
    assert contract.payload_sha256(body1) == contract.payload_sha256(body2)
    assert len(contract.payload_sha256(body1)) == 64


def test_build_site_event_recovered():
    evt = contract.build_site_event(
        "recovered",
        {
            "site_id": "site-1",
            "collector_id": "datacenter",
            "minutes_down": 12,
            "resolved_at": "2026-12-03T15:00:00+00:00",
            "fired_at": "2026-12-03T14:48:00+00:00",
        },
    )
    assert evt.eventType == "site.recovered"
    assert evt.state == "recovered"
    assert evt.device.externalId == "site-1"
    assert evt.device.type == "site"
    assert evt.correlation.incidentKey == "netpulse:site:site-1"


def test_build_site_event_recovered_links_active():
    stale = contract.build_site_event(
        "stale",
        {
            "site_id": "site-1",
            "fired_at": "2026-12-03T14:48:00+00:00",
            "last_seen_at": "2026-12-03T14:47:00+00:00",
        },
    )
    recovered = contract.build_site_event(
        "recovered",
        {
            "site_id": "site-1",
            "fired_at": "2026-12-03T14:48:00+00:00",
            "resolved_at": "2026-12-03T15:00:00+00:00",
        },
    )
    assert recovered.correlation.relatedEventId == stale.eventId


def test_mapping_alert_returns_none_for_missing_device():
    alert = {**ALERT, "labels": {**ALERT["labels"], "device_id": ""}}
    assert mapping.map_alert(alert) is None
