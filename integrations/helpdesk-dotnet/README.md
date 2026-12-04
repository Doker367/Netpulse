# Kit .NET — NetPulse Integration para HelpDesk Enterprise

Implementación de referencia para el receptor de eventos de NetPulse en
HelpDesk Enterprise (ASP.NET Core 10, EF Core 10, PostgreSQL, Hangfire,
SignalR). **No se compiló en este entorno** porque no hay SDK .NET instalado;
está escrito para que lo copies y adaptes a tus entidades reales.

- Contrato y operación del lado NetPulse: [`docs/integrations/helpdesk.md`](../../docs/integrations/helpdesk.md)
- Diseño completo: [`docs/superpowers/specs/2026-12-03-netpulse-helpdesk-design.md`](../../docs/superpowers/specs/2026-12-03-netpulse-helpdesk-design.md)

## Qué incluye

| Carpeta | Contenido |
|---|---|
| `Contracts/` | DTOs del evento, constantes y DTOs de lectura |
| `Security/` | Opciones, validador HMAC y filtro de autorización |
| `Application/` | Interfaces de dominio, procesador y reglas de prioridad |
| `Infrastructure/` | Entidad EF Core, configuración, store y cliente NetPulse |
| `Api/` | Controlador `POST /api/integrations/netpulse/v1/events` |
| `Worker/` | Job de Hangfire con reintentos |
| `Migrations/` | SQL sugerido para PostgreSQL |
| `Examples/` | Adaptadores de ejemplo para CMDB e Incident Management |

## Integración paso a paso

### 1. Copiar el proyecto

Copia `HelpDesk.Modules.NetpulseIntegration/` dentro de tu solución y añade
la referencia desde el proyecto API/Web:

```xml
<ProjectReference Include="..\HelpDesk.Modules.NetpulseIntegration\HelpDesk.Modules.NetpulseIntegration.csproj" />
```

### 2. Registrar la entidad en tu DbContext

```csharp
public DbSet<NetpulseEventEntity> NetpulseEvents => Set<NetpulseEventEntity>();

protected override void OnModelCreating(ModelBuilder modelBuilder)
{
    base.OnModelCreating(modelBuilder);
    modelBuilder.ConfigureNetpulseIntegration();
}
```

Aplica la migración de `Migrations/20261203_AddNetpulseIntegration.sql` o
genera una migración de EF Core equivalente.

### 3. Registrar servicios

En `Program.cs`:

```csharp
using HelpDesk.Modules.NetpulseIntegration;
using HelpDesk.Modules.NetpulseIntegration.Application;
using Microsoft.EntityFrameworkCore;

builder.Services.AddNetpulseIntegration(builder.Configuration);

// El kit usa DbContext base para no acoplarse a tu contexto concreto.
builder.Services.AddScoped<DbContext>(sp => sp.GetRequiredService<HelpDeskDbContext>());

// Implementaciones de HelpDesk:
builder.Services.AddScoped<IAssetResolver, TuAssetResolver>();
builder.Services.AddScoped<IIncidentService, TuIncidentService>();
builder.Services.AddScoped<IRealtimeNotifier, TuSignalRNotifier>();
```

Hangfire debe estar configurado y con un servidor procesando jobs, como ya
lo está en HelpDesk. El controlador requiere `IBackgroundJobClient`.

### 4. Configurar `appsettings`

Copia la sección de [`appsettings.sample.json`](HelpDesk.Modules.NetpulseIntegration/appsettings.sample.json)
y usa secretos de tu almacén (no los dejes en el repositorio):

```json
{
  "Netpulse": {
    "Enabled": true,
    "KeyId": "v1",
    "Secrets": { "v1": "<secreto>" },
    "ReplayWindowSeconds": 300,
    "MaxBodyBytes": 65536,
    "BaseUrl": "https://netpulse.empresa.com",
    "ApiKey": "np_<api-key-viewer>"
  }
}
```

### 5. Implementar los puertos de dominio

- `IAssetResolver.FindByExternalIdAsync`: buscar en ITAM/CMDB por
  `device.externalId`. Si no existe, devolver `null`; el procesador crea el
  incidente sin activo para vinculación manual. **No crear un activo
  paralelo.**
- `IIncidentService.FindOpenByCorrelationAsync`: buscar un incidente abierto
  por `correlation.incidentKey` (guardada como clave externa). No buscar solo
  por `eventId`.
- `IIncidentService.CreateAsync`: usar el caso de uso existente de Incident
  Management, con `NetpulsePriorityMapper.Map(evt, asset)` como prioridad
  sugerida y `incidentKey` guardada.
- `IIncidentService.AddUpdateAsync`: agregar una actualización/nota con
  `eventId`, tipo, severidad y mensaje; no crear otro ticket.
- `IIncidentService.MarkRecoveredAsync`: registrar recuperación y dejar el
  incidente pendiente de cierre. **No cerrar automáticamente.**
- `IRealtimeNotifier`: emitir por SignalR a la vista de incidentes.

Los ejemplos en `Examples/` muestran la forma y los TODO a reemplazar.

### 6. Verificar

```bash
curl -i -X POST 'https://helpdesk.empresa.com/api/integrations/netpulse/v1/events' \
  -H 'Content-Type: application/json' \
  -H 'X-NetPulse-Event-Id: evt-...' \
  -H 'X-NetPulse-Timestamp: 1764...' \
  -H 'X-NetPulse-Key-Id: v1' \
  -H 'X-NetPulse-Signature: v1=...' \
  -H 'Idempotency-Key: evt-...' \
  --data-raw '<body>'
```

El script de firma está en
[`docs/integrations/helpdesk.md`](../../docs/integrations/helpdesk.md#probar-el-webhook-a-mano).

Respuestas:

- `202`: evento persistido y job encolado.
- `200`: duplicado idempotente (mismo `eventId` y mismo hash).
- `401`: firma, timestamp o key id inválidos.
- `409`: mismo `eventId` con payload distinto.
- `413`: body mayor a 64 KiB.
- `415`: `Content-Type` no JSON.
- `422`: modelo inválido.

## Flujo implementado

1. `NetpulseHmacFilter` lee el body crudo, valida tamaño, cabeceras, timestamp
   y HMAC-SHA256. Deja el body rebobinado para el model binding.
2. El controlador valida `schemaVersion`, `eventId` y `Idempotency-Key`.
3. Persiste `NetpulseEventEntity` con estado `received` y hash SHA-256 del
   payload.
4. Encola `ProcessNetpulseEventJob` en Hangfire y responde `202`.
5. El job resuelve activo, busca incidente abierto, crea o actualiza, marca
   recuperación si aplica, guarda `processed` y notifica por SignalR.
6. Si falla, incrementa intentos, guarda `failed` y Hangfire reintenta. Al
   agotar 5 intentos el evento queda `dead` para revisión operativa.

## Prioridad sugerida

`NetpulsePriorityMapper` es un punto de partida:

| Evento | Prioridad |
|---|---|
| `device.down`, `site.unreachable`, `security.alert`, severidad critical | P1 |
| `high.cpu`, `high.memory`, `packet.loss.high` | P2 (P1 si el activo es crítico/core) |
| `*.recovered` | P3; no subir prioridad |

Ajusta la tabla a la matriz real de SLA de HelpDesk.

## Seguridad

- Firma sobre **bytes crudos**, no sobre el objeto deserializado.
- El controlador lleva `[AllowAnonymous]` a propósito: la autenticación es la
  firma HMAC. Sin él, una `FallbackPolicy` global de ASP.NET Core podría
  devolver 401 antes de que el filtro HMAC se ejecute.
- Ventana anti-replay de 300 s; relojes sincronizados.
- `Secrets` admite `v1` y `v2` para rotar sin caída.
- Comparación en tiempo constante.
- Límite de 64 KiB y `[RequestSizeLimit]`.
- La API key de NetPulse es de rol `viewer` y se revoca desde NetPulse.
- No se guardan credenciales de NetPulse ni de los switches.

## Limitaciones y decisiones pendientes

- El kit no incluye implementaciones de ITAM/Incident Management: son tus
  servicios. Los adaptadores de ejemplo no compilan hasta que los conectes.
- No se compiló aquí. Valida con `dotnet build` en tu entorno y añade tests
  de integración con `WebApplicationFactory` + PostgreSQL real o Testcontainers.
- `interface.down`, `backup.failed` y `device.unreachable` están reservados;
  el receptor ya los acepta por esquema, pero NetPulse todavía no los emite.
- Si el activo no existe en CMDB, el incidente se crea sin activo. Define una
  cola de vinculación manual y no inventes un CI.
- La política de cierre es del flujo de HelpDesk: la recuperación de NetPulse
  no cierra el ticket.
