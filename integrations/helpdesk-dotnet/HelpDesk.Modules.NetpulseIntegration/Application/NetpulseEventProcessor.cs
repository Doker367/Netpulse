using System.Text.Json;
using HelpDesk.Modules.NetpulseIntegration.Contracts;
using Microsoft.Extensions.Logging;

namespace HelpDesk.Modules.NetpulseIntegration.Application;

/// <summary>
/// Orquesta el procesamiento idempotente de un evento: activo → incidente
/// abierto → crear/actualizar → recuperación → auditoría/notificación.
/// </summary>
public sealed class NetpulseEventProcessor
{
    private readonly INetpulseEventStore _store;
    private readonly IAssetResolver _assets;
    private readonly IIncidentService _incidents;
    private readonly IRealtimeNotifier _notifier;
    private readonly ILogger<NetpulseEventProcessor> _logger;

    public NetpulseEventProcessor(
        INetpulseEventStore store,
        IAssetResolver assets,
        IIncidentService incidents,
        IRealtimeNotifier notifier,
        ILogger<NetpulseEventProcessor> logger)
    {
        _store = store;
        _assets = assets;
        _incidents = incidents;
        _notifier = notifier;
        _logger = logger;
    }

    public async Task ProcessAsync(string eventId, CancellationToken ct)
    {
        var record = await _store.FindAsync(eventId, ct)
            ?? throw new InvalidOperationException($"Evento {eventId} no existe");

        if (string.Equals(record.Status, "processed", StringComparison.OrdinalIgnoreCase))
        {
            return;
        }

        NetpulseEvent? evt;
        try
        {
            evt = JsonSerializer.Deserialize<NetpulseEvent>(record.Payload, NetpulseJson.Options);
        }
        catch (JsonException ex)
        {
            await _store.MarkDeadAsync(eventId, $"JSON inválido: {ex.Message}", ct);
            return;
        }

        if (evt is null || !string.Equals(evt.EventId, eventId, StringComparison.Ordinal))
        {
            await _store.MarkDeadAsync(eventId, "eventId inconsistente en el payload", ct);
            return;
        }

        if (!string.Equals(evt.SchemaVersion, "1.0", StringComparison.Ordinal))
        {
            await _store.MarkDeadAsync(eventId, $"schemaVersion no soportada: {evt.SchemaVersion}", ct);
            return;
        }

        try
        {
            var asset = await _assets.FindByExternalIdAsync(evt.Device.ExternalId, ct);
            var incident = await _incidents.FindOpenByCorrelationAsync(evt.Correlation.IncidentKey, ct);

            if (incident is null)
            {
                incident = await _incidents.CreateAsync(evt, asset, ct);
            }
            else
            {
                await _incidents.AddUpdateAsync(incident, evt, ct);
            }

            if (evt.State == NetpulseStates.Recovered)
            {
                await _incidents.MarkRecoveredAsync(incident, evt, ct);
            }

            await _store.MarkProcessedAsync(eventId, incident.Id, asset?.Id, ct);

            var priority = NetpulsePriorityMapper.Map(evt, asset);
            await _notifier.NotifyAsync(
                new NetpulseNotification(evt.EventId, evt.EventType, evt.State, incident.Id, asset?.Id, priority),
                ct);

            _logger.LogInformation(
                "NetPulse evento {EventId} ({EventType}/{State}) procesado en incidente {IncidentId}",
                evt.EventId,
                evt.EventType,
                evt.State,
                incident.Id);
        }
        catch (Exception ex) when (ex is not OperationCanceledException)
        {
            var attempts = await _store.MarkFailedAsync(eventId, ex.Message, ct);
            if (attempts >= 5)
            {
                await _store.MarkDeadAsync(eventId, ex.Message, ct);
            }

            _logger.LogError(
                ex,
                "NetPulse evento {EventId} falló en intento {Attempts}",
                eventId,
                attempts);
            throw;
        }
    }
}
