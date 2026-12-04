"""NetPulse — API de lectura para la integración con HelpDesk.

Solo expone datos operativos de consulta. No permite escritura, comandos
ni acceso a credenciales de los dispositivos.
"""

import json
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.middleware.auth import JWTBearer
from app.middleware.rbac import requires_role
from app.services import device_health, inventory_svc, metrics_history_svc
from app.services.helpdesk import outbox
from app.services.helpdesk import service as helpdesk_service

router = APIRouter(
    prefix="/api/integrations/netpulse/v1",
    tags=["NetPulse Integration"],
)

AUTH = [Depends(JWTBearer()), Depends(requires_role("viewer"))]


def _public_device(device: dict) -> dict:
    """Lista blanca deliberada: nunca incluye community ni credenciales."""
    return {
        "externalId": device.get("id"),
        "name": device.get("id"),
        "ipAddress": device.get("hostname"),
        "type": device.get("type") or "unknown",
        "site": device.get("group"),
        "driver": device.get("driver"),
        "protocol": device.get("protocol"),
        "tags": device.get("tags") or [],
        "description": device.get("description") or "",
    }


@router.get("/health", dependencies=AUTH)
def health():
    """Estado de la integración y de la outbox, sin secretos."""
    state = helpdesk_service.status()
    return {
        "status": "ok" if state["enabled"] and state["configured"] else "disabled",
        "time": datetime.now(timezone.utc).isoformat(),
        **state,
    }


@router.get("/devices", dependencies=AUTH)
def list_devices(
    group: Optional[str] = Query(None, description="Filtrar por grupo/sitio"),
    type: Optional[str] = Query(None, description="Filtrar por tipo"),
    q: Optional[str] = Query(None, description="Buscar por id, nombre o IP"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Inventario seguro de dispositivos."""
    items = [_public_device(d) for d in inventory_svc.list_devices()]
    if group:
        items = [d for d in items if d["site"] == group]
    if type:
        items = [d for d in items if d["type"] == type]
    if q:
        needle = q.strip().lower()
        items = [
            d
            for d in items
            if needle in str(d["externalId"]).lower()
            or needle in str(d["ipAddress"]).lower()
            or needle in str(d["name"]).lower()
        ]
    total = len(items)
    return {
        "items": items[offset : offset + limit],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get("/devices/{external_id}", dependencies=AUTH)
def get_device(external_id: str):
    """Detalle seguro de un dispositivo."""
    device = inventory_svc.get_device(external_id)
    if not device:
        raise HTTPException(404, f"Dispositivo '{external_id}' no encontrado")
    return _public_device(device)


@router.get("/devices/{external_id}/status", dependencies=AUTH)
async def get_device_status(external_id: str):
    """Estado de conectividad usando la sonda existente de NetPulse."""
    device = inventory_svc.get_device(external_id)
    if not device:
        raise HTTPException(404, f"Dispositivo '{external_id}' no encontrado")
    result = await device_health.collect([device], simple=False)
    status = result.get(external_id, {})
    return {
        "externalId": external_id,
        "online": status.get("online"),
        "latencyMs": status.get("latency_ms"),
        "checkedAt": status.get("checked_at"),
        "stale": bool(status.get("stale", False)),
        "source": "device_health",
    }


@router.get("/devices/{external_id}/metrics", dependencies=AUTH)
def get_device_metrics(
    external_id: str,
    hours: float = Query(6, ge=0.1, le=168),
):
    """Historial nativo de métricas del dispositivo, sin PromQL."""
    device = inventory_svc.get_device(external_id)
    if not device:
        raise HTTPException(404, f"Dispositivo '{external_id}' no encontrado")
    samples = metrics_history_svc.device_series(external_id, hours=hours)
    return {
        "externalId": external_id,
        "hours": hours,
        "samples": samples,
        "latest": samples[-1] if samples else None,
    }


def _event_summary(row: dict) -> dict:
    return {
        "eventId": row.get("event_id"),
        "eventType": row.get("event_type"),
        "state": row.get("state"),
        "severity": row.get("severity"),
        "occurredAt": row.get("occurred_at"),
        "incidentKey": row.get("incident_key"),
        "status": row.get("status"),
        "attempts": row.get("attempts"),
        "createdAt": row.get("created_at"),
        "sentAt": row.get("sent_at"),
        "lastError": row.get("last_error"),
    }


@router.get("/devices/{external_id}/events", dependencies=AUTH)
def get_device_events(
    external_id: str,
    limit: int = Query(50, ge=1, le=200),
    before: Optional[str] = Query(None, description="Cursor createdAt"),
):
    """Eventos emitidos para un dispositivo, del más reciente al más viejo."""
    rows = outbox.list_events(
        device_external_id=external_id,
        limit=limit,
        before=before,
    )
    return {
        "items": [_event_summary(row) for row in rows],
        "nextCursor": rows[-1].get("created_at") if len(rows) == limit else None,
    }


@router.get("/events/{event_id}", dependencies=AUTH)
def get_event(event_id: str):
    """Payload completo y estado de entrega de un evento."""
    row = outbox.get(event_id)
    if not row:
        raise HTTPException(404, f"Evento '{event_id}' no encontrado")
    try:
        payload = json.loads(row["payload"])
    except (TypeError, ValueError):
        payload = None
    return {
        "event": payload,
        "delivery": _event_summary(row),
    }
