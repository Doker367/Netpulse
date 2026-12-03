"""NetPulse — Worker de entrega de eventos a HelpDesk.

Un único hilo daemon procesa la outbox. Los errores de red se reintentan
con backoff exponencial; los rechazos permanentes van a dead-letter.
"""

import json
import logging
import random
import threading
import time

from app.services.helpdesk import config, outbox, sender as sender_mod

logger = logging.getLogger(__name__)

_MAX_BACKOFF_S = 300.0


class HelpdeskWorker:
    """Procesa pendientes de la outbox y entrega a HelpDesk."""

    def __init__(
        self,
        sender=None,
        interval_s: float | None = None,
        db_path=None,
        max_attempts: int | None = None,
        retry_base_s: float | None = None,
    ):
        self._sender = sender
        self._interval_s = interval_s if interval_s is not None else config.WORKER_INTERVAL_S
        self._db_path = db_path
        self._max_attempts = max_attempts if max_attempts is not None else config.MAX_ATTEMPTS
        self._retry_base_s = retry_base_s if retry_base_s is not None else config.RETRY_BASE_S
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def _get_sender(self):
        if self._sender is None:
            self._sender = sender_mod.HttpSender(
                config.URL,
                config.SECRET,
                config.KEY_ID,
                config.TIMEOUT_S,
            )
        return self._sender

    def run_once(self, now: float | None = None) -> dict:
        """Procesa un lote. Devuelve contadores para logs/tests."""
        current = time.time() if now is None else now
        rows = outbox.claim_pending(now=current, limit=10, db_path=self._db_path)
        result = {"claimed": len(rows), "sent": 0, "retried": 0, "dead": 0}
        if not rows:
            return result

        sender = self._get_sender()
        for row in rows:
            event_id = row["event_id"]
            attempts = int(row.get("attempts") or 0)
            try:
                event = json.loads(row["payload"])
                body = row["payload"].encode("utf-8")
                outcome = sender.send(event, body)
            except Exception as exc:  # noqa: BLE001 — un payload roto no frena el lote
                outbox.mark_dead(event_id, f"payload inválido: {exc}", None, db_path=self._db_path)
                result["dead"] += 1
                logger.error("[helpdesk] payload inválido en %s: %s", event_id, exc)
                continue

            if outcome.ok:
                outbox.mark_sent(event_id, outcome.status_code or 202, db_path=self._db_path)
                result["sent"] += 1
                logger.info("[helpdesk] evento %s entregado (HTTP %s)", event_id, outcome.status_code)
                continue

            new_attempts = attempts + 1
            if outcome.retryable and new_attempts < self._max_attempts:
                delay = min(
                    _MAX_BACKOFF_S,
                    self._retry_base_s * (2 ** attempts),
                ) + random.uniform(0, 1)
                outbox.mark_retry(
                    event_id,
                    new_attempts,
                    current + delay,
                    outcome.error or "error desconocido",
                    outcome.status_code,
                    db_path=self._db_path,
                )
                result["retried"] += 1
                logger.warning(
                    "[helpdesk] reintento %s/%s para %s en %.1fs: %s",
                    new_attempts,
                    self._max_attempts,
                    event_id,
                    delay,
                    outcome.error,
                )
            else:
                outbox.mark_dead(
                    event_id,
                    outcome.error or f"HTTP {outcome.status_code}",
                    outcome.status_code,
                    db_path=self._db_path,
                )
                result["dead"] += 1
                logger.error(
                    "[helpdesk] evento %s a dead-letter tras %s intentos: %s",
                    event_id,
                    new_attempts,
                    outcome.error,
                )
        return result

    def start(self) -> bool:
        """Arranca el hilo si la integración está habilitada y configurada."""
        if not config.ENABLED:
            logger.info("[helpdesk] integración deshabilitada (NETPULSE_HELPDESK_ENABLED=false)")
            return False
        errors = config.validation_errors()
        if errors:
            logger.error("[helpdesk] configuración inválida: %s", "; ".join(errors))
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        try:
            outbox.init_db(self._db_path)
            outbox.reset_stale_sending(300, db_path=self._db_path)
            outbox.purge(config.RETENTION_DAYS, db_path=self._db_path)
        except Exception as exc:  # noqa: BLE001 — no impedir el arranque de la API
            logger.error("[helpdesk] no se pudo preparar la outbox: %s", exc)
            return False
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name="helpdesk-worker",
            daemon=True,
        )
        self._thread.start()
        logger.info("[helpdesk] worker iniciado (intervalo %.1fs)", self._interval_s)
        return True

    def _loop(self) -> None:
        while not self._stop_event.wait(self._interval_s):
            try:
                self.run_once()
            except Exception as exc:  # noqa: BLE001 — el hilo no debe morir
                logger.exception("[helpdesk] error en el ciclo del worker: %s", exc)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
