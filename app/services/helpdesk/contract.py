"""NetPulse — Contrato de eventos para HelpDesk (v1).

Construye eventos deterministas y seguros. Nunca incluye credenciales,
community SNMP ni datos de conexión de los equipos.
"""

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from app.services.helpdesk import mapping

SCHEMA_VERSION = "1.0"
SOURCE = "NetPulse"

#: Namespace fijo para IDs deterministas. No cambiar sin versionar el contrato.
_NAMESPACE = uuid.UUID("6f1c2f8a-4d7e-5b3a-9c0d-1e2f3a4b5c6d")

_PROTOCOL_LABELS = {
    "snmp": "SNMP",
    "ssh": "SSH",
    "telnet": "TELNET",
    "https": "HTTPS",
    "http": "HTTP",
}

_SAFE_LABEL_KEYS = ("team", "instance", "job", "site_id", "collector_id")


class DeviceRef(BaseModel):
    """Referencia segura a un dispositivo o sitio."""

    externalId: str
    name: str
    ipAddress: str | None = None
    type: str = "unknown"
    site: str | None = None
    driver: str | None = None
    protocol: str | None = None


class EventDetails(BaseModel):
    """Evidencia técnica acotada del evento."""

    protocol: str | None = None
    message: str = ""
    alertName: str | None = None
    fingerprint: str | None = None
    lastSuccessfulCheck: str | None = None
    durationSeconds: int | None = None
    minutesWithoutContact: int | None = None
    reason: str | None = None
    collectorId: str | None = None
    labels: dict[str, str] = Field(default_factory=dict)


class Correlation(BaseModel):
    """Claves para que HelpDesk correlacione eventos e incidentes."""

    incidentKey: str
    relatedEventId: str | None = None


class NetpulseEvent(BaseModel):
    """Evento v1 emitido por NetPulse."""

    schemaVersion: str = SCHEMA_VERSION
    eventId: str
    source: str = SOURCE
    eventType: str
    state: Literal["active", "recovered"] = "active"
    occurredAt: str
    severity: Literal["critical", "warning", "info"] = "warning"
    device: DeviceRef
    details: EventDetails
    correlation: Correlation


def deterministic_event_id(base_event_type: str, external_id: str, state: str, origin_at: str) -> str:
    """UUIDv5 estable: el mismo evento repetido produce el mismo ID."""
    key = f"{base_event_type}|{external_id}|{state}|{origin_at}"
    return "evt-" + uuid.uuid5(_NAMESPACE, key).hex


def _protocol_label(value: str | None) -> str | None:
    if not value:
        return None
    text = str(value).strip().lower()
    return _PROTOCOL_LABELS.get(text, text.upper())


def safe_device(device: dict | None, external_id: str) -> DeviceRef:
    """Selecciona solo campos públicos del inventario.

    El inventario de NetPulse incluye ``community`` y credenciales; este
    DTO es una lista blanca deliberada.
    """
    data = device or {}
    return DeviceRef(
        externalId=str(data.get("id") or external_id),
        name=str(data.get("id") or external_id),
        ipAddress=data.get("hostname") or None,
        type=str(data.get("type") or "unknown"),
        site=data.get("group") or None,
        driver=data.get("driver") or None,
        protocol=data.get("protocol") or None,
    )


def _service_device() -> DeviceRef:
    return DeviceRef(
        externalId="netpulse-api",
        name="NetPulse API",
        type="service",
        site="NetPulse",
        protocol="https",
    )


def _safe_labels(labels: dict) -> dict[str, str]:
    return {
        key: str(labels[key])
        for key in _SAFE_LABEL_KEYS
        if labels.get(key) not in (None, "")
    }


def _message(alert: dict) -> str:
    annotations = alert.get("annotations") or {}
    labels = alert.get("labels") or {}
    return str(
        annotations.get("description")
        or annotations.get("summary")
        or labels.get("alertname")
        or "Evento de NetPulse"
    )


def _now_iso(now: datetime | None) -> str:
    return (now or datetime.now(timezone.utc)).isoformat()


def build_alert_event(
    alert: dict,
    device: dict | None = None,
    now: datetime | None = None,
) -> NetpulseEvent | None:
    """Construye un evento desde una alerta de Alertmanager.

    Devuelve ``None`` si la alerta no está mapeada o no tiene dispositivo.
    La búsqueda en inventario es perezosa para no crear ciclos de import.
    """
    mapped = mapping.map_alert(alert)
    if mapped is None:
        return None

    if mapped.service:
        device_ref = _service_device()
    else:
        if device is None:
            from app.services import inventory_svc

            device = inventory_svc.get_device(mapped.device_id)
        device_ref = safe_device(device, mapped.device_id)

    labels = alert.get("labels") or {}
    annotations = alert.get("annotations") or {}

    event_id = deterministic_event_id(
        mapped.base_event_type, device_ref.externalId, mapped.state, mapped.origin_at
    )
    related_event_id = None
    if mapped.state == "recovered":
        related_event_id = deterministic_event_id(
            mapped.base_event_type, device_ref.externalId, "active", mapped.origin_at
        )

    return NetpulseEvent(
        eventId=event_id,
        eventType=mapped.event_type,
        state=mapped.state,
        occurredAt=mapped.occurred_at,
        severity=mapped.severity,
        device=device_ref,
        details=EventDetails(
            protocol=_protocol_label(device_ref.protocol),
            message=_message(alert),
            alertName=str(labels.get("alertname") or "") or None,
            fingerprint=str(alert.get("fingerprint") or "") or None,
            lastSuccessfulCheck=None,
            durationSeconds=mapped.duration_seconds,
            labels=_safe_labels(labels),
        ),
        correlation=Correlation(
            incidentKey=f"netpulse:{device_ref.externalId}:{mapped.base_event_type}",
            relatedEventId=related_event_id,
        ),
    )


def build_site_event(kind: str, payload: dict, now: datetime | None = None) -> NetpulseEvent:
    """Construye un evento para el watchdog de sites.

    ``kind`` es ``"stale"`` o ``"recovered"``. El origen estable es
    ``fired_at`` para que activo y recuperado compartan correlación.
    """
    state = "recovered" if kind == "recovered" else "active"
    base_event_type = "site.unreachable"
    event_type = "site.recovered" if state == "recovered" else "site.unreachable"

    site_id = str(payload.get("site_id") or payload.get("device_id") or "unknown")
    fired_at = (
        payload.get("fired_at")
        or payload.get("last_seen_at")
        or payload.get("active_at")
        or _now_iso(now)
    )
    occurred_at = (
        payload.get("resolved_at") if state == "recovered" else None
    ) or payload.get("last_seen_at") or fired_at

    event_id = deterministic_event_id(base_event_type, site_id, state, str(fired_at))
    related_event_id = None
    if state == "recovered":
        related_event_id = deterministic_event_id(
            base_event_type, site_id, "active", str(fired_at)
        )

    message = str(
        payload.get("message")
        or payload.get("title")
        or (f"Site {site_id} recuperado" if state == "recovered" else f"Site {site_id} sin contacto")
    )
    minutes = payload.get("minutes_down")
    if minutes is None:
        minutes = payload.get("minutes_without_contact")

    return NetpulseEvent(
        eventId=event_id,
        eventType=event_type,
        state=state,
        occurredAt=str(occurred_at),
        severity="info" if state == "recovered" else str(payload.get("severity") or "critical"),
        device=DeviceRef(
            externalId=site_id,
            name=f"Site {site_id}",
            type="site",
            site=site_id,
        ),
        details=EventDetails(
            message=message,
            fingerprint=None,
            lastSuccessfulCheck=payload.get("last_seen_at"),
            minutesWithoutContact=int(minutes) if minutes is not None else None,
            reason=payload.get("reason") or payload.get("last_error"),
            collectorId=payload.get("collector_id"),
        ),
        correlation=Correlation(
            incidentKey=f"netpulse:site:{site_id}",
            relatedEventId=related_event_id,
        ),
    )


def canonical_json(event: NetpulseEvent) -> bytes:
    """Serialización exacta que se firma y se envía."""
    return json.dumps(
        event.model_dump(mode="json", by_alias=True, exclude_none=True),
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def payload_sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()
