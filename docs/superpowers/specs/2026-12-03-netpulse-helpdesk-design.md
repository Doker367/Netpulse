# Integración NetPulse ↔ HelpDesk Enterprise — Diseño

**Fecha:** 2026-12-03
**Estado:** aprobado por el usuario (diseño verbal) — pendiente de revisión del plan
**Alcance de este repositorio:** lado NetPulse + contrato + kit de referencia .NET.
**Fuera de este repositorio:** código real de HelpDesk Enterprise (`/Users/doker/HelpDeskEnterprise`, no accesible desde este entorno).

## 1. Intención

Convertir eventos operativos de NetPulse en incidentes gestionables en HelpDesk Enterprise, sin duplicar tickets ni inventario, y permitir que HelpDesk consulte el estado y las métricas de NetPulse desde el incidente y desde la CMDB.

El flujo objetivo:

1. NetPulse detecta una condición (dispositivo caído, CPU alta, pérdida de paquetes, alerta de seguridad, site sin heartbeat).
2. NetPulse normaliza el evento y lo encola en una outbox local.
3. NetPulse lo envía firmado por HTTPS a HelpDesk.
4. HelpDesk valida firma, timestamp, tamaño y origen.
5. HelpDesk aplica idempotencia por `eventId`.
6. HelpDesk resuelve el activo por `device.externalId`.
7. HelpDesk busca un incidente abierto por `correlation.incidentKey`.
8. Si no existe, crea el incidente con prioridad según severidad/tipo/sitio.
9. Si existe, agrega una actualización (no duplica).
10. Cuando llega un evento `recovered`, actualiza el incidente y lo deja listo para cierre del técnico.

## 2. Objetivos y no objetivos

### Objetivos

- Contrato de evento versionado, firmado y idempotente.
- Emisión confiable desde NetPulse con reintentos, backoff y dead-letter.
- Historial consultable de eventos emitidos.
- API de lectura para HelpDesk: dispositivos, estado, métricas y eventos.
- Autenticación de servicio con API key para lectura y HMAC para webhooks.
- Rotación de secreto HMAC sin ventana de caída.
- Kit .NET con contratos, validador, controlador, procesador, EF Core y Hangfire para que el equipo de HelpDesk lo adapte.

### No objetivos

- No crear un segundo sistema de tickets.
- No crear un inventario paralelo.
- No acceder directamente a las bases de datos de NetPulse ni de HelpDesk.
- No ejecutar SSH, Telnet o SNMP desde HelpDesk.
- No duplicar funciones de monitoreo en HelpDesk.
- No depender de Change Management (Fase 9).
- No inventar APIs de NetPulse que no existan.
- No modificar el servicio NetPulse en ejecución durante el desarrollo.

## 3. Restricciones reales encontradas en la auditoría de NetPulse

- NetPulse es FastAPI/Python, corre en `:8082`.
- La ingesta real de alertas es Prometheus Alertmanager → `POST /api/alerts/webhook`.
- El webhook saliente actual es genérico (`event`, `timestamp`, `data`), sin `eventId`, firma, reintentos ni historial de entregas.
- `notify_device_down/up` existen pero no se invocan desde ningún flujo.
- `device.id` es el identificador estable (`ctd-10`); `hostname` es la IP; `group` hace de sitio (`Datacenter`, `Site 1`).
- `list_devices()` expone `community` (secreto SNMP). La API de integración **debe** filtrarlo.
- `interface.down` no tiene métricas ni regla actual.
- `backup.failed` no existe; sí existe `backup_complete` y `compliance_violation`.
- `security.alert` solo puede originarse hoy en `BruteForceAttempt` (fuerza bruta contra la API de NetPulse).
- `device.unreachable` e `interface.down` quedan reservados en el contrato; no se emiten hasta que exista una fuente real.

## 4. Enfoques considerados

### A. Reutilizar el webhook genérico existente

Ventaja: cero cambios en NetPulse. Desventaja: no hay `eventId`, firma, reintentos, historial ni normalización; no cumple idempotencia ni seguridad. Se descarta.

### B. Módulo aditivo en NetPulse + contrato + kit .NET (elegido)

Añade un paquete `app/services/helpdesk/` y un router de integración. Se engancha en los puntos de origen reales (Alertmanager y watchdog) sin reescribir el monitoreo. Usa una outbox SQLite y un worker con reintentos. Entrega un kit .NET desacoplado de las entidades reales de HelpDesk mediante interfaces.

Ventaja: cumple los requisitos y no toca SNMP/SSH ni el flujo de tickets. Desventaja: requiere desplegar la versión modificada de NetPulse.

### C. Sidecar/proxy externo

Ventaja: no toca NetPulse. Desventaja: duplica estado, no tiene acceso limpio a inventario/alertas y añade un servicio que operar. Se descarta por la restricción de no crear un servicio paralelo.

## 5. Contrato v1

### 5.1 Transporte

`POST {HELPDESK_BASE_URL}/api/integrations/netpulse/v1/events`

Cabeceras obligatorias:

| Cabecera | Valor |
|---|---|
| `Content-Type` | `application/json` |
| `X-NetPulse-Event-Id` | mismo `eventId` del cuerpo |
| `X-NetPulse-Timestamp` | epoch UNIX en segundos |
| `X-NetPulse-Key-Id` | identificador de la clave HMAC (`v1`, `v2`, ...) |
| `X-NetPulse-Signature` | `v1=<hex(HMAC-SHA256(secret, timestamp + "." + rawBody))>` |
| `Idempotency-Key` | mismo `eventId` |
| `User-Agent` | `NetPulse/<version>` |

Reglas de validación en HelpDesk:

- Timestamp dentro de ±300 s (configurable).
- Firma en tiempo constante.
- `eventId` del header = `eventId` del cuerpo.
- Tamaño máximo del body: 64 KiB.
- `Content-Type` JSON.
- Si `X-NetPulse-Key-Id` no está en el conjunto activo, 401.
- Si el `eventId` ya fue procesado con el mismo hash de payload, 200 idempotente.
- Si el `eventId` ya existe con payload distinto, 409 (conflicto de integridad).

### 5.2 Cuerpo

```json
{
  "schemaVersion": "1.0",
  "eventId": "evt-6f1c2f8a4d7e5b3a9c0d1e2f3a4b5c6d",
  "source": "NetPulse",
  "eventType": "device.down",
  "state": "active",
  "occurredAt": "2026-12-03T14:20:00-06:00",
  "severity": "critical",
  "device": {
    "externalId": "ctd-10",
    "name": "ctd-10",
    "ipAddress": "10.148.0.10",
    "type": "switch",
    "site": "Datacenter",
    "driver": "alcatel_aos",
    "protocol": "snmp"
  },
  "details": {
    "protocol": "SNMP",
    "message": "El dispositivo no responde",
    "alertName": "DeviceDown",
    "fingerprint": "a1b2c3d4",
    "lastSuccessfulCheck": null,
    "durationSeconds": 300,
    "labels": {
      "team": "netops"
    }
  },
  "correlation": {
    "incidentKey": "netpulse:ctd-10:device.down",
    "relatedEventId": null
  }
}
```

Campos:

- `schemaVersion`: `"1.0"`.
- `eventId`: determinista, `evt-` + UUIDv5 hex (32 hex). Mismo evento repetido ⇒ mismo ID.
- `source`: `"NetPulse"`.
- `eventType`: ver tabla.
- `state`: `"active"` o `"recovered"`.
- `occurredAt`: ISO-8601 con offset. Para `active`, `startsAt`; para `recovered`, `endsAt`/`resolved_at`.
- `severity`: `"critical" | "warning" | "info"`.
- `device`: datos seguros; nunca credenciales, community SNMP, passwords ni claves.
- `details`: evidencia técnica acotada.
- `correlation.incidentKey`: clave estable para que HelpDesk encuentre el incidente abierto.
- `correlation.relatedEventId`: para `recovered`, el `eventId` del evento activo.

### 5.3 Tipos de evento y mapeo

| Fuente NetPulse | `eventType` activo | `eventType` recuperado | Estado |
|---|---|---|---|
| Alerta `DeviceDown` | `device.down` | `device.recovered` | Implementado |
| Alerta `DeviceHighCpu` | `high.cpu` | `high.cpu` + `state=recovered` | Implementado |
| Alerta `DeviceHighMemory` | `high.memory` | `high.memory` + `state=recovered` | Implementado |
| Alerta `DevicePacketLoss` | `packet.loss.high` | `packet.loss.high` + `state=recovered` | Implementado |
| Alerta `BruteForceAttempt` | `security.alert` | `security.alert` + `state=recovered` | Implementado (CI de servicio) |
| Watchdog de site | `site.unreachable` | `site.recovered` | Implementado |
| Alerta `HighNapalmErrorRate` | — | — | No mapeado (no es caída) |
| Alerta `DeviceHighLatency` | — | — | Reservado (`high.latency`) |
| Métrica de interfaz | `interface.down` | — | Reservado: no hay fuente |
| Backup | `backup.failed` | — | Reservado: no hay fuente |
| NAPALM agotado | `device.unreachable` | — | Reservado: `device.down` ya cubre |

`site.unreachable` / `site.recovered` son una extensión documentada del contrato para el watchdog de sites. HelpDesk puede vincularlas a un sitio/colector de la CMDB o crear un incidente sin activo.

### 5.4 Identidad y correlación

- `device.externalId` = `device.id` de NetPulse. Es la única clave de unión con la CMDB.
- `device.site` = `group` de NetPulse (`Datacenter`, `Site 1`, ...).
- `incidentKey` = `netpulse:{externalId}:{baseEventType}`.
  - `device.down` y `device.recovered` comparten `netpulse:{id}:device.down`.
  - `high.cpu` activo y recuperado comparten `netpulse:{id}:high.cpu`.
  - Site: `netpulse:site:{site_id}`.
- `eventId` = UUIDv5(namespace fijo, `{baseEventType}|{externalId}|{state}|{occurredAtOrigen}`).
- Para `recovered`, `relatedEventId` se calcula con el mismo `startsAt` del evento activo.

### 5.5 Severidad y prioridad

NetPulse envía `severity`; HelpDesk decide prioridad. Matriz sugerida:

| Condición | Severidad | Prioridad sugerida |
|---|---|---|
| `device.down` / `site.unreachable` | critical | P1 |
| `security.alert` | critical | P1 |
| `high.cpu` / `high.memory` / `packet.loss.high` | warning | P2 |
| `device.recovered` / `site.recovered` / `*.recovered` | info | Sin subir prioridad; actualizar y dejar para cierre |

Reglas adicionales sugeridas: si el activo es de sitio `Datacenter` o grupo `Core`, no bajar de P2; si el activo está en mantenimiento, no crear incidente (NetPulse ya suprime el envío).

## 6. Diseño NetPulse

### 6.1 Archivos

```
app/services/helpdesk/
  __init__.py
  config.py          # env + defaults, sin secretos en logs
  contract.py        # modelos Pydantic + construcción determinista
  mapping.py         # Alertmanager/watchdog -> borrador de evento
  outbox.py          # SQLite: enqueue, estados, consultas, retención
  signer.py          # HMAC-SHA256
  sender.py          # httpx, headers, resultado de envío
  worker.py          # bucle con backoff, DLQ, retención
  service.py         # fachada: emit_from_alert, emit_site_event, start/stop
app/routers/helpdesk.py  # API de lectura /api/integrations/netpulse/v1/*
tests/test_helpdesk_*.py
docs/integrations/helpdesk.md
```

### 6.2 Flujo de emisión

1. `alerts.py` recibe el payload de Alertmanager.
2. Tras suprimir mantenimiento, por cada alerta llama a `helpdesk_service.emit_from_alert(alert)` fuera del event loop (`run_blocking`).
3. `mapping` decide si la alerta se mapea; si no, se ignora con log debug.
4. `contract` construye el evento con datos seguros del inventario.
5. `outbox.enqueue` inserta con `INSERT OR IGNORE` por `event_id`.
6. El worker toma pendientes, firma y envía.
7. 2xx ⇒ `sent`; 4xx no reintentable ⇒ `dead`; 5xx/red/timeout ⇒ backoff exponencial con jitter; al agotar intentos ⇒ `dead`.
8. El worker purga eventos `sent`/`dead` más antiguos que la retención.

El watchdog llama a `emit_site_event` en `_notify_stale` y `_notify_recovered` después de la notificación existente.

### 6.3 Outbox

SQLite en `runtime/helpdesk_outbox.db` (configurable). Tabla `helpdesk_events`:

- `event_id` TEXT PK
- `event_type`, `state`, `severity`, `occurred_at`
- `device_external_id`, `incident_key`
- `payload` TEXT (JSON exacto que se firma)
- `payload_sha256` TEXT
- `status` (`pending|sending|sent|dead`)
- `attempts`, `next_attempt_at`, `last_error`, `response_status`
- `created_at`, `updated_at`, `sent_at`

Índices por `(status, next_attempt_at)` y `(device_external_id, created_at)`.

### 6.4 Configuración

Variables de entorno (documentadas en `.env.example`):

```
NETPULSE_HELPDESK_ENABLED=false
NETPULSE_HELPDESK_URL=https://helpdesk.example.com
NETPULSE_HELPDESK_SECRET=
NETPULSE_HELPDESK_KEY_ID=v1
NETPULSE_HELPDESK_TIMEOUT_S=10
NETPULSE_HELPDESK_MAX_ATTEMPTS=8
NETPULSE_HELPDESK_RETRY_BASE_S=5
NETPULSE_HELPDESK_RETENTION_DAYS=30
NETPULSE_HELPDESK_DB_PATH=runtime/helpdesk_outbox.db
```

Si `ENABLED=true` pero falta URL o secreto, el servicio no arranca el worker y registra un error claro; la API de lectura sigue funcionando.

### 6.5 API de lectura

Prefijo: `/api/integrations/netpulse/v1`, autenticación `Bearer` con API key `np_` rol `viewer` (o JWT viewer).

- `GET /health` — estado de la integración y de la outbox (sin secretos).
- `GET /devices?group=&type=&q=&limit=&offset=` — inventario seguro, sin `community`.
- `GET /devices/{externalId}` — detalle seguro.
- `GET /devices/{externalId}/status` — sonda de salud existente (`device_health.collect`).
- `GET /devices/{externalId}/metrics?hours=6` — última muestra + serie nativa.
- `GET /devices/{externalId}/events?limit=50&before=` — eventos emitidos para el dispositivo.
- `GET /events/{eventId}` — payload y estado de entrega.

No se exponen endpoints de escritura ni comandos.

## 7. Diseño del kit .NET (referencia)

Namespaces y carpetas:

```
HelpDesk.Modules.NetpulseIntegration/
  Contracts/        # DTOs, enums, JSON options
  Security/         # HMAC validator, replay window, key ring
  Application/      # processor, interfaces de dominio
  Infrastructure/   # EF Core entities/config, NetpulseClient
  Api/              # controller + filter
  Worker/           # Hangfire job
```

Flujo del receptor:

1. `NetpulseHmacFilter` lee el body crudo, valida timestamp, key id y firma.
2. `NetpulseEventsController` deserializa, valida `schemaVersion` y `eventId`.
3. Persiste el evento en `NetpulseEvents` con estado `received`; si ya existe:
   - mismo hash ⇒ `200` idempotente;
   - hash distinto ⇒ `409`.
4. Encola `ProcessNetpulseEventJob` en Hangfire y responde `202`.
5. El job:
   - resuelve el activo por `externalId` (`IAssetResolver`);
   - busca incidente abierto por `incidentKey` (`IIncidentService`);
   - si `state=active`: crea o agrega actualización;
   - si `state=recovered`: agrega actualización de recuperación y marca `RecoveredAt`, sin cerrar;
   - registra auditoría y notifica por SignalR (`IRealtimeNotifier`);
   - marca el evento `processed` o `failed` con error.
6. Reintentos de Hangfire con backoff; tras N intentos, `dead` y alerta operativa.

Interfaces que el equipo de HelpDesk implementa:

```csharp
public interface IAssetResolver {
    Task<NetpulseAsset?> FindByExternalIdAsync(string externalId, CancellationToken ct);
}

public interface IIncidentService {
    Task<IncidentRef?> FindOpenByCorrelationAsync(string incidentKey, CancellationToken ct);
    Task<IncidentRef> CreateAsync(NetpulseEvent evt, NetpulseAsset asset, CancellationToken ct);
    Task AddUpdateAsync(IncidentRef incident, NetpulseEvent evt, CancellationToken ct);
    Task MarkRecoveredAsync(IncidentRef incident, NetpulseEvent evt, CancellationToken ct);
}
```

El kit no asume entidades concretas de HelpDesk. Incluye un adaptador de ejemplo y una migración SQL sugerida; el equipo debe cambiar nombres de tablas/columnas y el mapeo de prioridades.

## 8. Seguridad

- HTTPS obligatorio en producción; NetPulse rechaza `http://` salvo `localhost` en desarrollo.
- Secreto HMAC independiente por integración, rotable; se envía `keyId` para permitir dos claves activas.
- Ventana anti-replay de 300 s; `eventId` idempotente.
- Límite de payload 64 KiB y rate limit en el receptor.
- API key de NetPulse para HelpDesk con rol `viewer`, revocable; no se reutilizan credenciales de usuario.
- Nunca se envían `community`, `password`, `username`, `enable_password` ni claves.
- Logs de NetPulse sin secreto ni cuerpo completo; solo `eventId`, tipo, estado y error acotado.
- Auditoría de cada evento recibido/procesado/rechazado en HelpDesk.

## 9. Observabilidad y fallos

- Contadores de outbox: pending, sent, dead; último error.
- Logs estructurados con `eventId`, `eventType`, `externalId`, `attempt`, `status`.
- Si HelpDesk está caído, los eventos quedan en outbox y se reintentan; no se pierden.
- Si NetPulse se reinicia, la outbox persiste y el worker retoma pendientes.
- Si el evento es viejo (`occurredAt` > 24 h), HelpDesk puede marcarlo como `stale` y no crear incidente; se registra igual.
- Si el activo no existe en CMDB, HelpDesk crea el incidente sin activo y lo deja en una cola de vinculación manual.
- Si el payload no cumple el esquema, 422 y auditoría; no se reintenta.

## 10. Pruebas

NetPulse:

- Contrato: IDs deterministas, campos seguros, `relatedEventId`, snapshot de JSON.
- Mapping: cada alerta, firing/resolved, alertas no mapeadas.
- Firma: vector HMAC conocido, timestamp, key id.
- Outbox: idempotencia, estados, backoff, DLQ, retención.
- Worker: 2xx, 4xx, 5xx, timeout, reintentos, sin red.
- API: autenticación, filtrado de `community`, status, metrics, events, 404.
- Hook Alertmanager: se encola un evento y no se rompe la respuesta si la outbox falla.

Kit .NET: se entrega con instrucciones de compilación y pruebas; no se compila en este entorno porque no hay SDK .NET y el usuario pidió no instalar nada.

## 11. Despliegue

1. Copiar el módulo y el router al repo de NetPulse.
2. Añadir variables al `.env` (sin commitear el secreto).
3. Crear el secreto: `openssl rand -hex 32`.
4. Registrar en HelpDesk la misma clave con `keyId`.
5. Crear API key en NetPulse (`viewer`) para HelpDesk.
6. Desplegar NetPulse y verificar `GET /api/integrations/netpulse/v1/health`.
7. Configurar la URL de HelpDesk y habilitar.
8. Probar con un payload firmado y verificar incidente/actualización.

## 12. Fases posteriores

- `interface.down` cuando existan métricas/reglas de interfaces.
- `backup.failed` cuando el flujo de backup emita fallo.
- `device.unreachable` si se separa de `device.down`.
- Enriquecimiento con topología y sitio desde CMDB.
- Panel UI en HelpDesk (estado de conexión, dispositivos, historial).
- Rotación automática de secretos y métricas de integración.
