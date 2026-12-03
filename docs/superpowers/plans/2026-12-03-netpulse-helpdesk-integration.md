# NetPulse ↔ HelpDesk Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Emitir eventos operativos normalizados, firmados e idempotentes desde NetPulse hacia HelpDesk, exponer una API de lectura segura y entregar un kit .NET de referencia para el receptor.

**Architecture:** Módulo aditivo `app/services/helpdesk/` con contrato Pydantic, mapping desde Alertmanager/watchdog, outbox SQLite y worker con reintentos. Router de solo lectura `/api/integrations/netpulse/v1/*`. Kit .NET desacoplado por interfaces en `integrations/helpdesk-dotnet/`.

**Tech Stack:** Python 3.14, FastAPI, Pydantic v2, httpx, sqlite3, pytest; .NET 10/C# de referencia (no compilado en este entorno).

**Spec:** `docs/superpowers/specs/2026-12-03-netpulse-helpdesk-design.md`

## Global Constraints

- No modificar `/opt/netpulse` (servicio en ejecución); trabajar solo en `/home/pulse/netpulse-helpdesk`.
- No instalar dependencias ni SDK .NET.
- No exponer `community`, `password`, `username`, `enable_password` ni secretos.
- No crear endpoints de escritura ni ejecutar SSH/Telnet/SNMP desde HelpDesk.
- No inventar `interface.down` ni `backup.failed`: quedan reservados.
- Todo hook nuevo debe ser tolerante a fallos: nunca romper la respuesta de Alertmanager/watchdog.
- Los tests no deben tocar red real, config real ni la outbox real.
- Mantener estilo del repo: módulos pequeños, español en docstrings, logs con `logger`.

## Review Focus

- Un secreto SNMP (`community`) filtrado en `/devices` o en un evento: el DTO debe seleccionar campos, nunca volcar el dict del inventario.
- Un reintento de Alertmanager con el mismo `startsAt` debe producir el mismo `eventId` y no duplicar incidente.
- Un evento `resolved` debe actualizar el incidente existente, no crear uno nuevo, incluso si el `eventId` es distinto.
- Un fallo de SQLite/HTTP en el hook no debe cambiar el status ni el cuerpo de `/api/alerts/webhook`.
- Un `eventId` repetido con payload distinto debe ser detectable por hash (409 en HelpDesk, no silencio).

---

### Task 0: Preparar rama de trabajo

**Files:**
- No files.

**Interfaces:**
- Consumes: copia en `/home/pulse/netpulse-helpdesk`.
- Produces: rama `feature/helpdesk-integration`, base de tests verificada.

- [ ] **Step 1: Crear rama**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
git checkout -b feature/helpdesk-integration
```

- [ ] **Step 2: Verificar baseline**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_inventory_api.py tests/test_alerts_admin.py -q
```
Expected: `17 passed`.

---

### Task 1: Configuración, contrato y mapping

**Files:**
- Create: `app/services/helpdesk/__init__.py`
- Create: `app/services/helpdesk/config.py`
- Create: `app/services/helpdesk/contract.py`
- Create: `app/services/helpdesk/mapping.py`
- Test: `tests/test_helpdesk_contract.py`

**Interfaces:**
- Consumes: `app.services.inventory_svc.get_device(device_id)`, `app.core.settings.BASE_DIR`.
- Produces:
  - `config.ENABLED: bool`, `config.URL: str`, `config.SECRET: str`, `config.KEY_ID: str`, `config.DB_PATH: Path`, `config.configured() -> bool`
  - `contract.NetpulseEvent`, `contract.DeviceRef`, `contract.EventDetails`, `contract.Correlation`
  - `contract.build_alert_event(alert: dict, device: dict | None = None, now: datetime | None = None) -> NetpulseEvent | None`
  - `contract.build_site_event(kind: str, payload: dict, now: datetime | None = None) -> NetpulseEvent`
  - `contract.canonical_json(event: NetpulseEvent) -> bytes`
  - `contract.payload_sha256(body: bytes) -> str`
  - `mapping.map_alert(alert: dict) -> AlertMapping | None`

- [ ] **Step 1: Escribir tests que fallan**

`tests/test_helpdesk_contract.py`:
```python
from datetime import datetime, timezone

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
    assert b" " not in body1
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


def test_mapping_alert_returns_none_for_missing_device():
    alert = {**ALERT, "labels": {**ALERT["labels"], "device_id": ""}}
    assert mapping.map_alert(alert) is None
```

- [ ] **Step 2: Ejecutar y verificar fallo**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_helpdesk_contract.py -q
```
Expected: FAIL with `ModuleNotFoundError: app.services.helpdesk`.

- [ ] **Step 3: Implementar `config.py`**

Constantes con `os.getenv`, defaults del spec; `DB_PATH` debe resolverse en cada llamada para que los tests puedan monkeypatchear. `configured()` devuelve `bool(URL and SECRET)`.

- [ ] **Step 4: Implementar `mapping.py`**

`AlertMapping` dataclass con `base_event_type`, `event_type`, `state`, `severity`, `device_id`, `origin_at`, `occurred_at`, `duration_seconds`, `service`. Mapa:
`DeviceDown -> ("device.down","device.recovered")`, `DeviceHighCpu -> ("high.cpu",None)`, `DeviceHighMemory -> ("high.memory",None)`, `DevicePacketLoss -> ("packet.loss.high",None)`, `BruteForceAttempt -> ("security.alert",None)`. `resolved` ⇒ `state="recovered"` y severidad `info`. `origin_at` siempre `startsAt` para que el ID sea estable. Sin `device_id` y sin ser servicio ⇒ `None`.

- [ ] **Step 5: Implementar `contract.py`**

Modelos Pydantic con alias camelCase (los nombres de campo ya son camelCase). `safe_device` selecciona solo `id/hostname/type/group/driver/protocol`; `protocol` en `details` se normaliza a mayúsculas (`SNMP`, `SSH`, `TELNET`). `canonical_json` usa `model_dump(mode="json", by_alias=True, exclude_none=True)`, `separators=(",", ":")`, `ensure_ascii=False`. `build_alert_event` usa `inventory_svc.get_device` solo si `device is None` y hay `device_id`; nunca vuelca el dict. `build_site_event` usa `fired_at` como origen estable.

- [ ] **Step 6: Ejecutar tests**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_helpdesk_contract.py -q
```
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
cd /home/pulse/netpulse-helpdesk
git add app/services/helpdesk/__init__.py app/services/helpdesk/config.py app/services/helpdesk/contract.py app/services/helpdesk/mapping.py tests/test_helpdesk_contract.py
git commit -m "feat(helpdesk): contrato de eventos y mapping desde Alertmanager"
```

---

### Task 2: Outbox SQLite

**Files:**
- Create: `app/services/helpdesk/outbox.py`
- Test: `tests/test_helpdesk_outbox.py`

**Interfaces:**
- Consumes: `contract.NetpulseEvent`, `contract.canonical_json`, `contract.payload_sha256`, `config.DB_PATH`.
- Produces:
  - `init_db(db_path: Path | None = None) -> None`
  - `enqueue(event: NetpulseEvent, body: bytes | None = None, db_path: Path | None = None) -> bool`
  - `claim_pending(now: float | None = None, limit: int = 10, db_path: Path | None = None) -> list[dict]`
  - `mark_sent(event_id: str, response_status: int, db_path: Path | None = None) -> None`
  - `mark_retry(event_id: str, attempts: int, next_attempt_at: float, error: str, response_status: int | None, db_path: Path | None = None) -> None`
  - `mark_dead(event_id: str, error: str, response_status: int | None, db_path: Path | None = None) -> None`
  - `get(event_id: str, db_path: Path | None = None) -> dict | None`
  - `list_events(device_external_id: str | None = None, limit: int = 50, before: str | None = None, db_path: Path | None = None) -> list[dict]`
  - `counts(db_path: Path | None = None) -> dict[str, int]`
  - `purge(retention_days: int, db_path: Path | None = None) -> int`
  - `reset_stale_sending(older_than_s: int = 300, db_path: Path | None = None) -> int`

- [ ] **Step 1: Escribir tests que fallan**

`tests/test_helpdesk_outbox.py` con fixture `db_path(tmp_path)` y un helper `_event()` que use `contract.build_alert_event` con el mismo `ALERT`/`DEVICE` del Task 1. Casos:
- `enqueue` inserta y devuelve `True`; segunda vez `False`; `counts()["pending"] == 1`.
- `claim_pending` devuelve el evento y deja `status == "sending"`.
- `mark_sent` deja `sent` y `sent_at` no nulo.
- `mark_retry` deja `pending`, `attempts=1`, `next_attempt_at` futuro.
- `mark_dead` deja `dead` con `last_error`.
- `list_events(device_external_id="ctd-10")` devuelve el evento; con otro ID, vacío.
- `get("no-existe") is None`.
- `purge(30)` borra un `sent` con `created_at` antiguo (insertar con SQL directo o `mark_sent` y actualizar `created_at`).
- `reset_stale_sending` devuelve un `sending` a `pending`.

- [ ] **Step 2: Ejecutar y verificar fallo**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_helpdesk_outbox.py -q
```
Expected: FAIL `ModuleNotFoundError`.

- [ ] **Step 3: Implementar `outbox.py`**

Esquema descrito en el spec. `connect` usa `sqlite3.connect(str(path), timeout=10, check_same_thread=False)`, `PRAGMA journal_mode=WAL`, `row_factory=sqlite3.Row`. `enqueue` serializa el evento si `body is None`, calcula hash y usa `INSERT OR IGNORE`. `claim_pending` usa `BEGIN IMMEDIATE`, selecciona `status='pending' AND next_attempt_at <= now ORDER BY next_attempt_at LIMIT ?`, actualiza a `sending` y devuelve dicts con `payload` y `payload_sha256`. `list_events` ordena por `created_at DESC` y filtra `before` por `created_at < before`.

- [ ] **Step 4: Ejecutar tests**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_helpdesk_outbox.py -q
```
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
cd /home/pulse/netpulse-helpdesk
git add app/services/helpdesk/outbox.py tests/test_helpdesk_outbox.py
git commit -m "feat(helpdesk): outbox SQLite idempotente"
```

---

### Task 3: Firma HMAC, sender y worker

**Files:**
- Create: `app/services/helpdesk/signer.py`
- Create: `app/services/helpdesk/sender.py`
- Create: `app/services/helpdesk/worker.py`
- Test: `tests/test_helpdesk_signer.py`
- Test: `tests/test_helpdesk_worker.py`

**Interfaces:**
- Consumes: `config`, `outbox`.
- Produces:
  - `signer.sign(secret: str, timestamp: int | str, body: bytes) -> str`
  - `sender.SendResult(ok: bool, retryable: bool, status_code: int | None, error: str | None)`
  - `sender.HttpSender(url: str, secret: str, key_id: str, timeout_s: float = 10.0, client_factory=None)`
  - `sender.HttpSender.send(event: dict, body: bytes) -> SendResult`
  - `worker.HelpdeskWorker(sender=None, interval_s=None, db_path=None, max_attempts=None, retry_base_s=None)`
  - `worker.HelpdeskWorker.run_once(now: float | None = None) -> dict`
  - `worker.HelpdeskWorker.start() -> bool`, `stop() -> None`

- [ ] **Step 1: Escribir tests que fallan**

`tests/test_helpdesk_signer.py`:
```python
from app.services.helpdesk import signer

def test_sign_known_vector():
    assert signer.sign("s3cr3t", "1700000000", b'{"eventId":"evt-test"}') == (
        "v1=b6fe0bcee828595d7319e90d11636f65a007f0c7003503fd247418e5f36f8be5"
    )

def test_sign_changes_with_timestamp_and_body():
    a = signer.sign("s3cr3t", "1", b"{}")
    b = signer.sign("s3cr3t", "2", b"{}")
    c = signer.sign("s3cr3t", "1", b'{"a":1}')
    assert len({a, b, c}) == 3
```

`tests/test_helpdesk_worker.py` define `FakeSender` con cola de resultados y `sent_events`. Casos:
- `run_once` con `SendResult(ok=True, retryable=False, status_code=202, error=None)` ⇒ `sent`.
- `SendResult(ok=False, retryable=True, status_code=503, ...)` con `max_attempts=3` ⇒ `pending`, `attempts=1`, `next_attempt_at > now`.
- `SendResult(ok=False, retryable=False, status_code=422, ...)` ⇒ `dead`.
- Tres fallos retryables con `max_attempts=2` ⇒ `dead`.
- `HelpdeskWorker(interval_s=0.01).start()` con `config.ENABLED=False` ⇒ `False`.
- El worker no envía si no hay eventos.

- [ ] **Step 2: Ejecutar y verificar fallo**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_helpdesk_signer.py tests/test_helpdesk_worker.py -q
```
Expected: FAIL.

- [ ] **Step 3: Implementar `signer.py`, `sender.py`, `worker.py`**

`signer.sign` construye `f"{timestamp}.".encode() + body`, HMAC-SHA256 hex con prefijo `v1=`. `HttpSender.send` arma headers del spec, usa `httpx.Client(timeout=...)`, `client.post(url, content=body, headers=headers)`. `2xx` ok; `408/425/429` o `>=500` retryable; otro `4xx` no retryable; excepción de red retryable. `worker.run_once` toma `limit=10`, envía y actualiza según resultado; backoff `min(300, retry_base_s * (2 ** attempts)) + random.uniform(0, 1)`. `start` valida `config.ENABLED` y `config.configured()`, inicializa DB, recupera `sending` viejos, arranca `threading.Thread(daemon=True)` con `stop_event.wait(interval_s)`. `stop` hace `join(timeout=5)`.

- [ ] **Step 4: Ejecutar tests**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_helpdesk_signer.py tests/test_helpdesk_worker.py -q
```
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
cd /home/pulse/netpulse-helpdesk
git add app/services/helpdesk/signer.py app/services/helpdesk/sender.py app/services/helpdesk/worker.py tests/test_helpdesk_signer.py tests/test_helpdesk_worker.py
git commit -m "feat(helpdesk): firma HMAC, envio HTTP y worker con reintentos"
```

---

### Task 4: Fachada de emisión y hooks

**Files:**
- Create: `app/services/helpdesk/service.py`
- Modify: `app/routers/alerts.py:137-238`
- Modify: `app/services/remote/watchdog_svc.py:339-390`
- Test: `tests/test_helpdesk_hooks.py`

**Interfaces:**
- Consumes: `contract`, `outbox`, `worker`, `inventory_svc`.
- Produces:
  - `service.emit_from_alert(alert: dict, now: datetime | None = None) -> dict | None`
  - `service.emit_site_event(kind: str, payload: dict) -> dict | None`
  - `service.start() -> bool`, `service.stop() -> None`
  - `service.status() -> dict`

- [ ] **Step 1: Escribir tests que fallan**

`tests/test_helpdesk_hooks.py`:
- `test_alert_webhook_enqueues_helpdesk_event`: monkeypatch `alerts_router.ALERTMANAGER_TOKEN="tok"`, monkeypatch `helpdesk_service.emit_from_alert` para capturar la alerta y devolver `{"eventId":"x"}`. `TestClient(app).post("/api/alerts/webhook", json={"alerts":[ALERT]}, headers={"X-Alertmanager-Token":"tok"})`; assert 200 y que se llamó una vez con `alert["labels"]["alertname"] == "DeviceDown"`.
- `test_alert_webhook_survives_helpdesk_failure`: monkeypatch `emit_from_alert` para lanzar `RuntimeError`; el POST sigue devolviendo 200 y `delivered >= 1`.
- `test_watchdog_stale_emits_site_event`: monkeypatch `helpdesk_service.emit_site_event`; llamar `watchdog_svc._notify_stale(entry, now)` con un entry mínimo; assert `kind == "stale"` y `payload["site_id"] == "site-1"`.
- `test_watchdog_recovered_emits_site_event`: igual con `_notify_recovered`.

No usar la outbox real: monkeypatch `config.ENABLED=True` solo si hace falta, y `outbox.enqueue`/`service` según el test.

- [ ] **Step 2: Ejecutar y verificar fallo**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_helpdesk_hooks.py -q
```
Expected: FAIL.

- [ ] **Step 3: Implementar `service.py`**

`emit_from_alert` retorna `None` si `not config.ENABLED`; construye el evento con `contract.build_alert_event`; si `None`, retorna `None`; `body = canonical_json`; `inserted = outbox.enqueue(event, body)`; retorna `{"eventId": event.eventId, "inserted": inserted}`. Envuelve todo en `try/except Exception` con `logger.exception` y retorna `None` (nunca propaga). `emit_site_event` análogo con `contract.build_site_event`. `start/stop` gestionan un singleton `_worker`. `status` devuelve `enabled`, `configured`, `urlHost` (solo host, sin path ni query), `counts`.

- [ ] **Step 4: Enganchar Alertmanager**

En `alerts.py`, importar `from app.services.helpdesk import service as helpdesk_service`. Dentro del loop, después de la supresión y antes de `notify_event`:
```python
try:
    await run_blocking(
        helpdesk_service.emit_from_alert,
        alert,
        timeout=env_timeout("NETPULSE_HELPDESK_ENQUEUE_TIMEOUT_S", 5.0),
        label="encolar evento helpdesk",
    )
except Exception as exc:  # noqa: BLE001
    logger.warning("[alerts] no se pudo encolar en HelpDesk: %s", exc)
```
No cambiar el resto del flujo. Añadir `queued` al response solo si se implementa; no es obligatorio.

- [ ] **Step 5: Enganchar watchdog**

En `_notify_stale`, después de `notifications_svc.notify_event(...)`:
```python
try:
    from app.services.helpdesk import service as helpdesk_service
    helpdesk_service.emit_site_event("stale", data)
except Exception as exc:  # noqa: BLE001
    logger.warning("[watchdog] no se pudo encolar site_stale en HelpDesk: %s", exc)
```
En `_notify_recovered`, análogo con `"recovered"` y `data` que incluya `fired_at` desde `entry`.

- [ ] **Step 6: Ejecutar tests**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_helpdesk_hooks.py tests/test_remote_watchdog.py tests/test_fase1_hardening.py -q
```
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
cd /home/pulse/netpulse-helpdesk
git add app/services/helpdesk/service.py app/routers/alerts.py app/services/remote/watchdog_svc.py tests/test_helpdesk_hooks.py
git commit -m "feat(helpdesk): emitir eventos desde Alertmanager y watchdog"
```

---

### Task 5: API de lectura y wiring

**Files:**
- Create: `app/routers/helpdesk.py`
- Modify: `app/main.py:41-119` (lifespan) y `app/main.py:309-346` (include_router)
- Test: `tests/test_helpdesk_api.py`

**Interfaces:**
- Consumes: `inventory_svc`, `device_health`, `metrics_history_svc`, `outbox`, `service.status`.
- Produces:
  - `GET /api/integrations/netpulse/v1/health`
  - `GET /api/integrations/netpulse/v1/devices`
  - `GET /api/integrations/netpulse/v1/devices/{external_id}`
  - `GET /api/integrations/netpulse/v1/devices/{external_id}/status`
  - `GET /api/integrations/netpulse/v1/devices/{external_id}/metrics`
  - `GET /api/integrations/netpulse/v1/devices/{external_id}/events`
  - `GET /api/integrations/netpulse/v1/events/{event_id}`

- [ ] **Step 1: Escribir tests que fallan**

`tests/test_helpdesk_api.py`:
- Helper `VIEWER = {"Authorization": "Bearer " + create_access_token({"sub":"viewer","role":"viewer"})}`.
- `test_auth_required`: sin header ⇒ 401/403.
- `test_health_ok`: monkeypatch `outbox.counts` ⇒ `{"pending":1,"sent":2,"dead":0}`; GET `/health` ⇒ 200, `body["outbox"]["pending"] == 1`, no contiene `SECRET`.
- `test_devices_excludes_secrets`: monkeypatch `inventory_svc.list_devices` devolviendo `DEVICE`; GET `/devices` ⇒ 200, item `externalId=="ctd-10"`, y `"community" not in json` (texto completo).
- `test_device_404`: `inventory_svc.get_device` devuelve `None`; GET `/devices/nope` ⇒ 404.
- `test_status_uses_health`: monkeypatch `device_health.collect` async ⇒ `{"ctd-10":{"online":True,"latency_ms":1.2,"checked_at":"...","stale":False}}`; GET `/devices/ctd-10/status` ⇒ `online is True`, `latencyMs == 1.2`.
- `test_metrics_uses_history`: monkeypatch `metrics_history_svc.device_series` ⇒ `[{"ts":1,"cpu":10}]`; GET `/devices/ctd-10/metrics?hours=1` ⇒ `latest["cpu"] == 10`.
- `test_events_uses_outbox`: monkeypatch `outbox.list_events` ⇒ `[{"eventId":"evt-1","eventType":"device.down"}]`; GET `/devices/ctd-10/events` ⇒ item.
- `test_event_detail_404`: monkeypatch `outbox.get` ⇒ `None`; GET `/events/nope` ⇒ 404.

- [ ] **Step 2: Ejecutar y verificar fallo**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_helpdesk_api.py -q
```
Expected: FAIL 404 (router no existe).

- [ ] **Step 3: Implementar router**

`APIRouter(prefix="/api/integrations/netpulse/v1", tags=["NetPulse Integration"])`, `AUTH = [Depends(JWTBearer()), Depends(requires_role("viewer"))]`. `_public_device(d)` selecciona `externalId, name, ipAddress, type, site, driver, protocol, tags, description`; `ipAddress` desde `hostname`; `site` desde `group`; nunca `community`. `list_devices` filtra por `group`, `type`, `q` (substring en id/name/ip) y pagina. `status` es `async` y llama `await device_health.collect([d], simple=False)`; mapea `latency_ms -> latencyMs`, `checked_at -> checkedAt`. `metrics` usa `metrics_history_svc.device_series(external_id, hours)` y devuelve `samples` + `latest`. `events` usa `outbox.list_events`; `nextCursor` = último `createdAt` si `len(items) == limit`. `event detail` usa `outbox.get`. `health` no expone URL completa ni secreto: `service.status()` ya devuelve solo host.

- [ ] **Step 4: Wiring en `main.py`**

Añadir `helpdesk` al import grande de routers y `app.include_router(helpdesk.router)` después de `alerts`. En lifespan, tras el watchdog:
```python
try:
    from app.services.helpdesk import service as helpdesk_service
    if helpdesk_service.start():
        print("🔗 Integración HelpDesk iniciada")
except Exception as e:
    print(f"⚠️ Integración HelpDesk no inició: {e}")
```
En shutdown, antes de `yield`? No: después del `yield`, antes de los collectors:
```python
try:
    from app.services.helpdesk import service as helpdesk_service
    helpdesk_service.stop()
except Exception:
    pass
```

- [ ] **Step 5: Ejecutar tests**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_helpdesk_api.py tests/test_helpdesk_hooks.py -q
```
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
cd /home/pulse/netpulse-helpdesk
git add app/routers/helpdesk.py app/main.py tests/test_helpdesk_api.py
git commit -m "feat(helpdesk): API de lectura y arranque del worker"
```

---

### Task 6: Documentación, configuración y esquema

**Files:**
- Create: `docs/integrations/helpdesk.md`
- Create: `docs/integrations/netpulse-events.v1.schema.json`
- Modify: `.env.example`
- Modify: `README.md` (sección Integraciones, enlace)
- Test: `tests/test_helpdesk_docs.py` (validación de que el schema y el ejemplo son JSON válidos)

**Interfaces:**
- Consumes: contrato implementado.
- Produces: documentación operativa y JSON Schema.

- [ ] **Step 1: Escribir test de documentación**

`tests/test_helpdesk_docs.py`:
```python
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def test_schema_is_valid_json():
    data = json.loads((ROOT / "docs/integrations/netpulse-events.v1.schema.json").read_text())
    assert data["$schema"].startswith("https://json-schema.org/")
    assert data["properties"]["eventType"]["type"] == "string"

def test_env_example_has_helpdesk_block():
    text = (ROOT / ".env.example").read_text()
    assert "NETPULSE_HELPDESK_ENABLED" in text
    assert "NETPULSE_HELPDESK_SECRET" in text
```

- [ ] **Step 2: Ejecutar y verificar fallo**

Run: `.venv/bin/python -m pytest tests/test_helpdesk_docs.py -q`
Expected: FAIL por archivos faltantes.

- [ ] **Step 3: Escribir documentación**

`docs/integrations/helpdesk.md` debe incluir: diagrama de flujo, contrato y cabeceras, tabla de eventos/mapeo, ejemplo `curl` firmado (script corto), configuración de NetPulse, creación de API key, rotación de secreto con `keyId`, endpoints de lectura, límites conocidos (`interface.down`, `backup.failed`), troubleshooting (401/409/422/timeout), y enlace al kit .NET.

- [ ] **Step 4: Escribir JSON Schema**

Schema draft 2020-12 con `required` (`schemaVersion,eventId,source,eventType,state,occurredAt,severity,device,details,correlation`), `additionalProperties: false`, `eventType` enum con los tipos implementados y reservados, `state` enum, `severity` enum.

- [ ] **Step 5: Añadir `.env.example`**

Bloque comentado con las variables del spec; el secreto vacío y una nota de `openssl rand -hex 32`. No tocar `.env`.

- [ ] **Step 6: Ejecutar tests**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest tests/test_helpdesk_docs.py -q
```
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
cd /home/pulse/netpulse-helpdesk
git add docs/integrations/helpdesk.md docs/integrations/netpulse-events.v1.schema.json .env.example README.md tests/test_helpdesk_docs.py
git commit -m "docs(helpdesk): contrato, configuracion y esquema v1"
```

---

### Task 7: Kit .NET de referencia

**Files:**
- Create: `integrations/helpdesk-dotnet/README.md`
- Create: `integrations/helpdesk-dotnet/HelpDesk.Modules.NetpulseIntegration/HelpDesk.Modules.NetpulseIntegration.csproj`
- Create: `.../Contracts/NetpulseEvent.cs`
- Create: `.../Contracts/NetpulseEventTypes.cs`
- Create: `.../Security/NetpulseOptions.cs`
- Create: `.../Security/NetpulseSignatureValidator.cs`
- Create: `.../Security/NetpulseHmacFilter.cs`
- Create: `.../Application/INetpulseEventStore.cs`
- Create: `.../Application/IAssetResolver.cs`
- Create: `.../Application/IIncidentService.cs`
- Create: `.../Application/NetpulseEventProcessor.cs`
- Create: `.../Application/NetpulsePriorityMapper.cs`
- Create: `.../Infrastructure/NetpulseEventEntity.cs`
- Create: `.../Infrastructure/NetpulseModelBuilderExtensions.cs`
- Create: `.../Infrastructure/NetpulseClient.cs`
- Create: `.../Api/NetpulseEventsController.cs`
- Create: `.../Worker/ProcessNetpulseEventJob.cs`
- Create: `.../DependencyInjection.cs`
- Create: `.../appsettings.sample.json`
- Create: `.../Migrations/20261203_AddNetpulseIntegration.sql`
- Create: `.../Examples/IncidentServiceAdapter.example.cs`
- Create: `.../Examples/AssetResolverAdapter.example.cs`
- Test: none (no .NET SDK). Documentar que es referencia no compilada.

**Interfaces:**
- Consumes: contrato v1 del spec.
- Produces: clases y documentos que el equipo de HelpDesk copia/adapta.

- [ ] **Step 1: Escribir contratos C#**

Records con `[JsonPropertyName]` para todos los campos del JSON. `NetpulseEventTypes` con constantes. `NetpulseOptions` con `Enabled`, `KeyId`, `Secrets` (`Dictionary<string,string>`), `ReplayWindowSeconds=300`, `MaxBodyBytes=65536`, `BaseUrl`, `ApiKey`.

- [ ] **Step 2: Escribir validador y filtro HMAC**

`NetpulseSignatureValidator.Validate(secret, timestamp, body, signature, replayWindow, now)`:
- parse timestamp, rechazar fuera de ventana;
- `HMACSHA256` sobre `timestamp + "." + body` (UTF-8);
- comparar en tiempo constante con `CryptographicOperations.FixedTimeEquals`;
- exigir prefijo `v1=`.
`NetpulseHmacFilter` lee body con `EnableBuffering`, limita tamaño, resuelve secreto por `X-NetPulse-Key-Id`, valida y guarda `RawBody`/`EventId` en `HttpContext.Items`; devuelve 401/413 con `ObjectResult`.

- [ ] **Step 3: Escribir controlador y procesador**

Controlador `POST events` con `[RequestSizeLimit(65536)]`, `[ServiceFilter(typeof(NetpulseHmacFilter))]`. Verifica `schemaVersion == "1.0"`, `eventId` header/body, y `Idempotency-Key`. Calcula SHA-256 del body; si existe evento:
- mismo hash ⇒ `200` con `{"status":"duplicate"}`;
- distinto ⇒ `409`.
Si no existe, guarda `NetpulseEventEntity` con `Status="received"` y encola `ProcessNetpulseEventJob`; responde `202`.
`NetpulseEventProcessor` implementa el flujo del spec: asset → incidente abierto por `incidentKey` → crear/actualizar → `MarkRecoveredAsync` si `state=="recovered"` → `MarkProcessedAsync` → notificar. Si no hay activo, crea incidente sin activo y deja constancia.

- [ ] **Step 4: Escribir EF Core, Hangfire y cliente**

`NetpulseEventEntity` con PK `EventId`, `PayloadHash`, `Payload`, `Status`, `Attempts`, `LastError`, `IncidentId`, `AssetId`, `ReceivedAt`, `ProcessedAt`. `NetpulseModelBuilderExtensions.ConfigureNetpulseIntegration(this ModelBuilder)` configura tabla `netpulse_events`, índices y longitudes. `ProcessNetpulseEventJob` con `[AutomaticRetry(Attempts = 5)]` y transición a `dead` al agotar. `NetpulseClient` con `HttpClient`, `Authorization: Bearer {ApiKey}`, métodos `GetHealthAsync`, `GetDeviceStatusAsync`, `GetDeviceMetricsAsync`, `GetDeviceEventsAsync`; DTOs de lectura.

- [ ] **Step 5: Escribir DI, settings y migración**

`AddNetpulseIntegration(this IServiceCollection, IConfiguration)` registra options, filtro, cliente, procesador y job; no registra implementaciones de dominio (las pone HelpDesk). `appsettings.sample.json` con `Netpulse` y secretos vacíos. SQL de migración con la tabla e índices.

- [ ] **Step 6: Escribir README y ejemplos**

README con: requisitos, pasos de integración (copiar carpeta, añadir `DbSet`/`ConfigureNetpulseIntegration`, implementar `IAssetResolver`/`IIncidentService`, registrar DI, migrar, configurar HMAC/API key, probar con curl), tabla de mapeo de prioridad, manejo de errores, rotación de clave, y advertencia de que el kit no se compiló aquí. Ejemplos de adaptadores con TODO claramente marcados.

- [ ] **Step 7: Verificación estática**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
grep -R "TODO" integrations/helpdesk-dotnet | head
find integrations/helpdesk-dotnet -type f | sort
```
Expected: archivos listados; los TODO son solo puntos de adaptación documentados.

- [ ] **Step 8: Commit**

```bash
cd /home/pulse/netpulse-helpdesk
git add integrations/helpdesk-dotnet
git commit -m "feat(helpdesk): kit .NET de referencia para recepcion e incidentes"
```

---

### Task 8: Verificación final y entrega

**Files:**
- Create: `docs/integrations/helpdesk-verification.md`

**Interfaces:**
- Consumes: todo lo anterior.
- Produces: evidencia de tests y guía de despliegue.

- [ ] **Step 1: Ejecutar suite completa**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/python -m pytest -q
```
Expected: toda la suite pasa. Si algún test preexistente falla por el entorno, documentar el fallo y demostrar que no lo introduce este cambio.

- [ ] **Step 2: Ejecutar lint**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
.venv/bin/ruff check app/services/helpdesk app/routers/helpdesk.py tests/test_helpdesk_*.py
```
Expected: `All checks passed!`.

- [ ] **Step 3: Smoke test sin red**

Run un script con `TestClient` que:
1. monkeypatchee `config.DB_PATH` a un tmp;
2. construya un evento `DeviceDown`;
3. `outbox.enqueue`;
4. `worker.run_once` con un `FakeSender` que devuelve 202;
5. consulte `GET /api/integrations/netpulse/v1/events/{eventId}` con token viewer y verifique `status == "sent"`.

Documentar la salida en `docs/integrations/helpdesk-verification.md`.

- [ ] **Step 4: Revisar diff**

Run:
```bash
cd /home/pulse/netpulse-helpdesk
git status --short
git diff --stat
```
Expected: solo archivos del cambio + tests + docs + kit. No `.env`, no bases, no secretos.

- [ ] **Step 5: Commit final**

```bash
cd /home/pulse/netpulse-helpdesk
git add docs/integrations/helpdesk-verification.md
git commit -m "test(helpdesk): evidencia de verificacion y smoke test"
```

- [ ] **Step 6: Entregar resumen**

Incluir: rama/commit, archivos, cómo aplicar el parche a `/opt/netpulse`, variables de entorno, cómo generar secreto, cómo crear API key, cómo probar con `curl`, y qué debe adaptar HelpDesk.

---

## Self-Review

- **Cobertura del spec:** contrato (Task 1), outbox/reintentos (2-3), hooks (4), API lectura (5), docs/schema (6), kit .NET (7), verificación (8). Los tipos reservados (`interface.down`, `backup.failed`, `device.unreachable`) están documentados y no simulados.
- **Consistencia de tipos:** `NetpulseEvent` usa camelCase; `eventId`, `incidentKey`, `relatedEventId` se usan igual en todas las tareas. `device_external_id` en outbox y `externalId` en API están mapeados explícitamente.
- **Revisión de fallos:** secreto filtrado (test en Task 1 y 5), reintento idempotente (Task 1/2/3), recuperación sin duplicado (Task 1/7), hook tolerante (Task 4), payload distinto (Task 7).
- **Proporción:** el plan define firmas y pruebas; no transcribe todos los cuerpos.
