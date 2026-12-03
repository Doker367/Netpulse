"""NetPulse — HelpDesk integration configuration.

Lee la configuración de la integración desde variables de entorno.
No contiene secretos en código ni los registra.
"""

import os
from pathlib import Path

from app.core.settings import BASE_DIR


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


ENABLED = _bool("NETPULSE_HELPDESK_ENABLED", False)
URL = os.getenv("NETPULSE_HELPDESK_URL", "").strip().rstrip("/")
SECRET = os.getenv("NETPULSE_HELPDESK_SECRET", "").strip()
KEY_ID = os.getenv("NETPULSE_HELPDESK_KEY_ID", "v1").strip() or "v1"
TIMEOUT_S = _float("NETPULSE_HELPDESK_TIMEOUT_S", 10.0)
MAX_ATTEMPTS = max(1, _int("NETPULSE_HELPDESK_MAX_ATTEMPTS", 8))
RETRY_BASE_S = max(0.1, _float("NETPULSE_HELPDESK_RETRY_BASE_S", 5.0))
RETENTION_DAYS = max(1, _int("NETPULSE_HELPDESK_RETENTION_DAYS", 30))
WORKER_INTERVAL_S = max(0.1, _float("NETPULSE_HELPDESK_WORKER_INTERVAL_S", 2.0))
MAX_PAYLOAD_BYTES = 64 * 1024
REPLAY_WINDOW_S = 300

DB_PATH = Path(
    os.getenv(
        "NETPULSE_HELPDESK_DB_PATH",
        str(BASE_DIR / "runtime" / "helpdesk_outbox.db"),
    )
)


def configured() -> bool:
    """True si hay URL y secreto para firmar y enviar."""
    return bool(URL and SECRET)


def validation_errors() -> list[str]:
    """Lista de problemas de configuración, sin exponer valores sensibles."""
    errors = []
    if not URL:
        errors.append("NETPULSE_HELPDESK_URL no está definida")
    elif not URL.startswith("https://") and not URL.startswith("http://localhost") and not URL.startswith("http://127.0.0.1"):
        errors.append("NETPULSE_HELPDESK_URL debe usar HTTPS (solo localhost admite HTTP)")
    if not SECRET:
        errors.append("NETPULSE_HELPDESK_SECRET no está definido")
    if len(SECRET) < 32 and SECRET:
        errors.append("NETPULSE_HELPDESK_SECRET debería tener al menos 32 caracteres")
    return errors
