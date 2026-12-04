"""NetPulse — Fachada de emisión de eventos a HelpDesk.

Los hooks nunca propagan excepciones: un fallo de la integración no debe
afectar a Alertmanager ni al watchdog.
"""

import logging
import threading
from datetime import datetime
from urllib.parse import urlparse

from app.services.helpdesk import config, contract, outbox, worker

logger = logging.getLogger(__name__)

_worker: worker.HelpdeskWorker | None = None
_worker_lock = threading.Lock()


def emit_from_alert(alert: dict, now: datetime | None = None) -> dict | None:
    """Convierte y encola una alerta. Devuelve el resultado o ``None``."""
    if not config.ENABLED:
        return None
    try:
        event = contract.build_alert_event(alert, now=now)
        if event is None:
            return None
        body = contract.canonical_json(event)
        inserted = outbox.enqueue(event, body)
        logger.info(
            "[helpdesk] evento %s (%s) encolado (nuevo=%s)",
            event.eventId,
            event.eventType,
            inserted,
        )
        return {"eventId": event.eventId, "inserted": inserted}
    except Exception as exc:  # noqa: BLE001 — el hook no debe romper el flujo
        logger.exception("[helpdesk] no se pudo encolar la alerta: %s", exc)
        return None


def emit_site_event(kind: str, payload: dict) -> dict | None:
    """Convierte y encola un evento del watchdog de sites."""
    if not config.ENABLED:
        return None
    try:
        event = contract.build_site_event(kind, payload)
        body = contract.canonical_json(event)
        inserted = outbox.enqueue(event, body)
        logger.info(
            "[helpdesk] evento %s (%s) encolado (nuevo=%s)",
            event.eventId,
            event.eventType,
            inserted,
        )
        return {"eventId": event.eventId, "inserted": inserted}
    except Exception as exc:  # noqa: BLE001
        logger.exception("[helpdesk] no se pudo encolar el evento de site: %s", exc)
        return None


def status() -> dict:
    """Estado seguro para el endpoint de salud (sin URL completa ni secreto)."""
    host = urlparse(config.URL).hostname if config.URL else None
    try:
        counts = outbox.counts()
    except Exception as exc:  # noqa: BLE001
        logger.warning("[helpdesk] no se pudo leer la outbox: %s", exc)
        counts = {"pending": 0, "sending": 0, "sent": 0, "dead": 0, "total": 0}
    return {
        "enabled": config.ENABLED,
        "configured": config.configured(),
        "urlHost": host,
        "outbox": counts,
        "errors": config.validation_errors() if config.ENABLED else [],
    }


def start() -> bool:
    """Arranca el worker una sola vez."""
    global _worker
    with _worker_lock:
        if _worker is not None:
            return True
        candidate = worker.HelpdeskWorker()
        started = candidate.start()
        if not started:
            return False
        _worker = candidate
        return True


def stop() -> None:
    global _worker
    with _worker_lock:
        if _worker is not None:
            _worker.stop()
            _worker = None
