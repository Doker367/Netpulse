"""NetPulse — Mapping de alertas a eventos de HelpDesk.

Solo se mapean alertas con significado operativo claro. Las alertas del
host de NetPulse o de la propia API se ignoran a propósito: no son activos
de la CMDB y generarían ruido.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

#: (tipo activo, tipo recuperado explícito o None)
_ALERT_TYPES: dict[str, tuple[str, str | None]] = {
    "DeviceDown": ("device.down", "device.recovered"),
    "DeviceHighCpu": ("high.cpu", None),
    "DeviceHighMemory": ("high.memory", None),
    "DevicePacketLoss": ("packet.loss.high", None),
    "BruteForceAttempt": ("security.alert", None),
}

_VALID_SEVERITIES = {"critical", "warning", "info"}


@dataclass(frozen=True)
class AlertMapping:
    """Resultado de mapear una alerta de Alertmanager."""

    base_event_type: str
    event_type: str
    state: str
    severity: str
    device_id: str
    origin_at: str
    occurred_at: str
    duration_seconds: int | None
    service: bool


def _parse_dt(value: Any) -> datetime | None:
    """Parsea ISO-8601 de Alertmanager; ignora el cero de Prometheus."""
    if not isinstance(value, str) or not value.strip():
        return None
    if value.startswith("0001-01-01"):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _normalize_severity(value: Any) -> str:
    text = str(value or "").strip().lower()
    return text if text in _VALID_SEVERITIES else "warning"


def map_alert(alert: dict) -> AlertMapping | None:
    """Convierte una alerta de Alertmanager en un borrador de evento.

    Devuelve ``None`` si la alerta no está mapeada o si no tiene un
    dispositivo asociado (salvo las alertas de servicio, como fuerza bruta).
    """
    labels = alert.get("labels") or {}
    alert_name = str(labels.get("alertname") or "").strip()
    spec = _ALERT_TYPES.get(alert_name)
    if spec is None:
        return None

    active_type, recovered_type = spec
    status = str(alert.get("status") or "firing").strip().lower()
    state = "recovered" if status == "resolved" else "active"

    device_id = str(labels.get("device_id") or "").strip()
    service = not device_id and alert_name == "BruteForceAttempt"
    if not device_id and not service:
        return None

    starts = _parse_dt(alert.get("startsAt"))
    ends = _parse_dt(alert.get("endsAt"))
    now = datetime.now(timezone.utc)

    if starts is not None:
        origin_at = starts.isoformat()
    elif ends is not None:
        origin_at = ends.isoformat()
    else:
        origin_at = now.isoformat()

    if state == "recovered" and ends is not None:
        occurred_at = ends.isoformat()
    elif starts is not None:
        occurred_at = starts.isoformat()
    else:
        occurred_at = now.isoformat()

    duration = None
    if starts is not None and ends is not None:
        duration = max(0, int((ends - starts).total_seconds()))

    event_type = recovered_type if state == "recovered" and recovered_type else active_type
    severity = "info" if state == "recovered" else _normalize_severity(labels.get("severity"))

    return AlertMapping(
        base_event_type=active_type,
        event_type=event_type,
        state=state,
        severity=severity,
        device_id=device_id or "netpulse-api",
        origin_at=origin_at,
        occurred_at=occurred_at,
        duration_seconds=duration,
        service=service,
    )
