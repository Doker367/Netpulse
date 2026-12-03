# Integración NetPulse → HelpDesk

Contrato v1 para convertir eventos operativos de NetPulse en incidentes y
actualizaciones en HelpDesk Enterprise, sin duplicar tickets ni inventario.

- Diseño: [`docs/superpowers/specs/2026-12-03-netpulse-helpdesk-design.md`](../superpowers/specs/2026-12-03-netpulse-helpdesk-design.md)
- Esquema JSON: [`netpulse-events.v1.schema.json`](netpulse-events.v1.schema.json)
- Kit .NET de referencia: [`integrations/helpdesk-dotnet/README.md`](../../integrations/helpdesk-dotnet/README.md)

## Flujo

```
Alertmanager ──► /api/alerts/webhook ──► mapping ──► outbox SQLite ──► worker
Watchdog de sites ─────────────────────► mapping ──► outbox SQLite ──► worker
                                                                        │
                                                                        ▼
                                      HelpDesk POST /api/integrations/netpulse/v1/events
                                                                        │
                                      valida HMAC + idempotencia + activo
                                                                        │
                                      crea o actualiza incidente
```

NetPulse sigue siendo el dueño del monitoreo. HelpDesk es el dueño del
incidente, la prioridad, el SLA y el cierre. HelpDesk nunca ejecuta SSH,
Telnet o SNMP.

## Contrato

### Cabeceras

| Cabecera | Obligatoria | Valor |
|---|---|---|
| `Content-Type` | Sí | `application/json` |
| `X-NetPulse-Event-Id` | Sí | Igual a `eventId` del cuerpo |
| `X-NetPulse-Timestamp` | Sí | Epoch UNIX en segundos |
| `X-NetPulse-Key-Id` | Sí | `v1`, `v2`, ... |
| `X-NetPulse-Signature` | Sí | `v1=<hex HMAC-SHA256(secret, timestamp + "." + rawBody)>` |
| `Idempotency-Key` | Sí | Igual a `eventId` |

El cuerpo firmado son los bytes exactos que se envían. HelpDesk debe validar
la firma sobre el body crudo, antes de deserializar.

### Cuerpo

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
    "message": "El dispositivo no responde desde hace 5 minutos",
    "alertName": "DeviceDown",
    "fingerprint": "abc123",
    "durationSeconds": 300,
    "labels": {"team": "netops"}
  },
  "correlation": {
    "incidentKey": "netpulse:ctd-10:device.down",
    "relatedEventId": null
  }
}
```

### Tipos y mapeo

| Fuente | `eventType` activo | Recuperación | Estado |
|---|---|---|---|
| `DeviceDown` | `device.down` | `device.recovered` | Implementado |
| `DeviceHighCpu` | `high.cpu` | `high.cpu` + `state=recovered` | Implementado |
| `DeviceHighMemory` | `high.memory` | `high.memory` + `state=recovered` | Implementado |
| `DevicePacketLoss` | `packet.loss.high` | `packet.loss.high` + `state=recovered` | Implementado |
| `BruteForceAttempt` | `security.alert` | `security.alert` + `state=recovered` | Implementado (CI de servicio) |
| Watchdog de site | `site.unreachable` | `site.recovered` | Implementado |
| `HighNapalmErrorRate` | — | — | No mapeado: no es una caída |
| `DeviceHighLatency` | — | — | Reservado (`high.latency`) |
| Métrica de interfaz | `interface.down` | — | Reservado: no hay fuente |
| Backup | `backup.failed` | — | Reservado: no hay fuente |
| NAPALM agotado | `device.unreachable` | — | Reservado: `device.down` ya cubre |

`state=recovered` significa que la condición desapareció. HelpDesk debe
actualizar el incidente y dejarlo listo para que el técnico lo cierre; no debe
cerrarlo automáticamente.

### Identidad y correlación

- `device.externalId` es el `id` del inventario NetPulse (`ctd-10`). Es la
  clave de unión con la CMDB.
- `device.site` es el `group` de NetPulse (`Datacenter`, `Site 1`).
- `correlation.incidentKey` es estable:
  - `netpulse:{externalId}:device.down`
  - `netpulse:{externalId}:high.cpu`
  - `netpulse:site:{siteId}`
- `eventId` es UUIDv5 determinista. Un reintento de Alertmanager con el mismo
  `startsAt` produce el mismo `eventId`.
- En recuperaciones, `correlation.relatedEventId` apunta al evento activo.

### Severidad y prioridad

NetPulse envía severidad; HelpDesk decide prioridad. Matriz sugerida:

| Evento | Severidad | Prioridad sugerida |
|---|---|---|
| `device.down`, `site.unreachable`, `security.alert` | critical | P1 |
| `high.cpu`, `high.memory`, `packet.loss.high` | warning | P2 |
| `*.recovered` | info | No subir; actualizar y dejar para cierre |

Ajusta por sitio/criticidad del activo en HelpDesk.

## Configuración en NetPulse

Añadir al `.env` (nunca commitear el secreto):

```env
NETPULSE_HELPDESK_ENABLED=true
NETPULSE_HELPDESK_URL=https://helpdesk.empresa.com
NETPULSE_HELPDESK_SECRET=<openssl rand -hex 32>
NETPULSE_HELPDESK_KEY_ID=v1
NETPULSE_HELPDESK_TIMEOUT_S=10
NETPULSE_HELPDESK_MAX_ATTEMPTS=8
NETPULSE_HELPDESK_RETRY_BASE_S=5
NETPULSE_HELPDESK_RETENTION_DAYS=30
NETPULSE_HELPDESK_DB_PATH=runtime/helpdesk_outbox.db
```

Reiniciar NetPulse. Si `ENABLED=true` y faltan URL o secreto, el worker no
arranca y se registra un error; la API de lectura sigue disponible.

Verificar:

```bash
curl -s -H "Authorization: Bearer np_..." \
  https://netpulse.empresa.com/api/integrations/netpulse/v1/health | jq
```

### API key para HelpDesk

Crear una clave de solo lectura (rol `viewer`) desde la UI o:

```bash
curl -s -X POST https://netpulse.empresa.com/api/security/api-keys \
  -H "Authorization: Bearer <JWT admin>" \
  -H "Content-Type: application/json" \
  -d '{"name":"HelpDesk Integration","role":"viewer"}'
```

La respuesta incluye `key` una sola vez (`np_...`). Guardarla en el secreto de
HelpDesk. Revocar con `DELETE /api/security/api-keys/{id}`.

### Rotación del secreto HMAC

1. HelpDesk acepta dos claves: `v1` (actual) y `v2` (nueva).
2. Cambiar `NETPULSE_HELPDESK_SECRET` y `NETPULSE_HELPDESK_KEY_ID=v2`.
3. Reiniciar NetPulse y confirmar eventos con `v2`.
4. Retirar `v1` en HelpDesk.

## API de lectura

Autenticación: `Authorization: Bearer np_...` (rol `viewer`).

| Método | Ruta | Uso |
|---|---|---|
| GET | `/api/integrations/netpulse/v1/health` | Estado de integración/outbox |
| GET | `/api/integrations/netpulse/v1/devices` | Inventario seguro |
| GET | `/api/integrations/netpulse/v1/devices/{externalId}` | Detalle |
| GET | `/api/integrations/netpulse/v1/devices/{externalId}/status` | Sonda online/latencia |
| GET | `/api/integrations/netpulse/v1/devices/{externalId}/metrics?hours=6` | Serie nativa |
| GET | `/api/integrations/netpulse/v1/devices/{externalId}/events` | Eventos emitidos |
| GET | `/api/integrations/netpulse/v1/events/{eventId}` | Payload y entrega |

La respuesta de dispositivos **no** incluye `community`, usuarios ni
contraseñas. El endpoint de estado usa la sonda TCP/ICMP existente; no abre
SSH.

## Probar el webhook a mano

```bash
SECRET='...'
BODY='{"schemaVersion":"1.0","eventId":"evt-00000000000000000000000000000001","source":"NetPulse","eventType":"device.down","state":"active","occurredAt":"2026-12-03T20:00:00+00:00","severity":"critical","device":{"externalId":"ctd-10","name":"ctd-10","ipAddress":"10.148.0.10","type":"switch","site":"Datacenter"},"details":{"message":"prueba"},"correlation":{"incidentKey":"netpulse:ctd-10:device.down"}}'
TS=$(date +%s)
SIG=$(printf '%s.%s' "$TS" "$BODY" | openssl dgst -sha256 -hmac "$SECRET" -hex | awk '{print $NF}')
curl -i -X POST 'https://helpdesk.empresa.com/api/integrations/netpulse/v1/events' \
  -H 'Content-Type: application/json' \
  -H "X-NetPulse-Event-Id: evt-00000000000000000000000000000001" \
  -H "X-NetPulse-Timestamp: $TS" \
  -H 'X-NetPulse-Key-Id: v1' \
  -H "X-NetPulse-Signature: v1=$SIG" \
  -H 'Idempotency-Key: evt-00000000000000000000000000000001' \
  --data-raw "$BODY"
```

Respuestas esperadas en HelpDesk:

- `202` evento aceptado y encolado.
- `200` duplicado idempotente (mismo `eventId` y mismo hash).
- `401` firma/timestamp/key id inválidos.
- `409` mismo `eventId` con payload distinto.
- `422` esquema inválido.

## Limitaciones conocidas

- `interface.down`, `backup.failed`, `device.unreachable` y `high.latency`
  están reservados. No se emiten hasta que exista una fuente real en NetPulse.
- `security.alert` se asocia hoy al servicio `netpulse-api`, no a un activo de
  red. HelpDesk puede crear el incidente sin activo o vincularlo a un CI de
  servicio.
- Alertmanager agrupa y repite alertas (`repeat_interval=4h`). El `eventId`
  determinista evita duplicados; HelpDesk además debe buscar por
  `incidentKey` para no abrir un incidente nuevo si cambia `startsAt`.
- La outbox es local a NetPulse. Si el disco se pierde, se pierden eventos no
  entregados; el resto del monitoreo no se ve afectado.

## Diagnóstico

| Síntoma | Revisión |
|---|---|
| `health` con `status=disabled` | `ENABLED`, `URL` y `SECRET` |
| Outbox con `pending` creciendo | Conectividad a HelpDesk, logs del worker |
| Outbox con `dead` | `last_error`/`response_status`; corregir y reencolar manualmente si aplica |
| `401` en HelpDesk | Reloj, `keyId`, secreto, firma sobre body crudo |
| `409` | `eventId` repetido con payload distinto; investigar origen |
| `422` | Comparar con `netpulse-events.v1.schema.json` |
