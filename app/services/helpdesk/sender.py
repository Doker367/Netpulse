"""NetPulse — Envío HTTP firmado a HelpDesk."""

import logging
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from app.services.helpdesk import signer

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SendResult:
    """Resultado de un intento de entrega."""

    ok: bool
    retryable: bool
    status_code: int | None
    error: str | None


def _is_local(host: str | None) -> bool:
    return host in {"localhost", "127.0.0.1", "::1"}


class HttpSender:
    """Envía un evento firmado con las cabeceras del contrato v1."""

    def __init__(
        self,
        url: str,
        secret: str,
        key_id: str,
        timeout_s: float = 10.0,
        client_factory=None,
    ):
        self.url = url
        self.secret = secret
        self.key_id = key_id
        self.timeout_s = timeout_s
        self._client_factory = client_factory or httpx.Client

    def send(self, event: dict, body: bytes) -> SendResult:
        parsed = urlparse(self.url)
        if parsed.scheme != "https" and not _is_local(parsed.hostname):
            return SendResult(False, False, None, "URL de HelpDesk sin HTTPS")

        timestamp = int(time.time())
        event_id = str(event.get("eventId") or "")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "NetPulse/helpdesk-v1",
            "X-NetPulse-Event-Id": event_id,
            "X-NetPulse-Timestamp": str(timestamp),
            "X-NetPulse-Key-Id": self.key_id,
            "X-NetPulse-Signature": signer.sign(self.secret, timestamp, body),
            "Idempotency-Key": event_id,
        }

        client = None
        try:
            client = self._client_factory(timeout=self.timeout_s)
            response = client.post(self.url, content=body, headers=headers)
            status = int(response.status_code)
            if 200 <= status < 300:
                return SendResult(True, False, status, None)
            retryable = status in {408, 425, 429} or status >= 500
            return SendResult(False, retryable, status, f"HTTP {status}")
        except httpx.HTTPError as exc:
            return SendResult(False, True, None, f"error de red: {exc}")
        except Exception as exc:  # noqa: BLE001 — no romper el worker
            logger.warning("[helpdesk] error inesperado enviando %s: %s", event_id, exc)
            return SendResult(False, True, None, f"error inesperado: {exc}")
        finally:
            close = getattr(client, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
