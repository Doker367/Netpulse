# Verificación — Integración NetPulse ↔ HelpDesk

Fecha: 2026-12-03
Rama: `feature/helpdesk-integration`
Base: `origin/main` (`6891bf6`)

## Tests de la integración

Comando:

```bash
.venv/bin/python -m pytest \
  tests/test_helpdesk_contract.py \
  tests/test_helpdesk_outbox.py \
  tests/test_helpdesk_signer.py \
  tests/test_helpdesk_sender.py \
  tests/test_helpdesk_worker.py \
  tests/test_helpdesk_hooks.py \
  tests/test_helpdesk_api.py \
  tests/test_helpdesk_docs.py -q
```

Resultado: **46 tests, 0 fallos** (8 API, 10 contrato, 3 docs, 4 hooks, 9 outbox,
4 sender, 2 signer, 6 worker).

## Suite completa

La suite completa tiene **48 fallos preexistentes** en este entorno, y la
lista es **idéntica** antes y después del cambio:

```bash
diff -u /tmp/opencode/fail-baseline.txt /tmp/opencode/fail-current.txt
# sin salida
```

Causas observadas (no relacionadas con la integración):

- `tests/test_traceroute.py`, `test_ui_scale_pagination.py`: falta
  `frontend/dist` en la copia de trabajo.
- `tests/test_fase2.py`, `test_retention.py`: rutas/estado de SQLite de
  auditoría en un entorno sin los datos runtime del host original.
- `tests/test_remote_ingest.py`, `test_remote_query.py`: base remota de
  colectores no inicializada en la copia.
- `tests/test_event_loop_13c.py`, `test_system_async_io.py`: dependencias de
  infraestructura local (Docker/estado del host) no disponibles.

No se introdujo ningún fallo nuevo.

## Smoke test

Se ejecutó un flujo real con `TestClient`:

1. construir `device.down`;
2. encolar en outbox temporal;
3. procesar con un sender falso que responde `202`;
4. consultar `GET /api/integrations/netpulse/v1/events/{eventId}` con token
   `viewer`.

Resultado:

```
SMOKE OK evt-d24732ee521e5905959db7f188c7327c sent
```

## Verificación estática

- `python -m compileall` sobre el módulo, router y tests: OK.
- JSON Schema y `appsettings.sample.json`: JSON válido.
- `ruff` no está instalado en el venv; no se instaló (restricción del usuario).
- El kit .NET **no se compiló**: no hay SDK .NET en el entorno y se pidió no
  instalar nada. Requiere `dotnet build` y tests en el repo real de HelpDesk.

## Seguridad comprobada por tests

- `community` y `password` no aparecen en `/devices` ni en el evento.
- Firma HMAC con vector conocido.
- Reintento con `503` y dead-letter con `422`/agotamiento.
- `eventId` determinista y `relatedEventId` en recuperaciones.
- Hook de Alertmanager tolera fallo de HelpDesk y mantiene `200`.
- Evento duplicado no inserta dos filas.

## Despliegue

1. Aplicar la rama o el diff sobre NetPulse.
2. Configurar `.env` (ver `.env.example`, bloque `NETPULSE_HELPDESK_*`).
3. Generar secreto: `openssl rand -hex 32`.
4. Registrar el mismo secreto/key id en HelpDesk.
5. Crear API key `viewer` en NetPulse y configurarla en HelpDesk.
6. Reiniciar NetPulse y verificar `/api/integrations/netpulse/v1/health`.
7. Integrar el kit .NET y compilar en el repo de HelpDesk.
No se tocó `/opt/netpulse` (servicio en ejecución), `.env`, bases de datos ni
secretos.
