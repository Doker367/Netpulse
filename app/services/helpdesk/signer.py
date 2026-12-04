"""NetPulse — Firma HMAC del webhook de HelpDesk."""

import hashlib
import hmac


def sign(secret: str, timestamp: int | str, body: bytes) -> str:
    """Firma ``timestamp.body`` con HMAC-SHA256 y prefijo de esquema ``v1=``."""
    message = f"{timestamp}.".encode("utf-8") + body
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"v1={digest}"
