using HelpDesk.Modules.NetpulseIntegration.Contracts;

namespace HelpDesk.Modules.NetpulseIntegration.Application;

/// <summary>Registro persistido de un evento recibido.</summary>
public sealed record NetpulseEventRecord(
    string EventId,
    string PayloadHash,
    string Payload,
    string Status,
    int Attempts,
    string? LastError,
    string? IncidentId,
    string? AssetId);

public interface INetpulseEventStore
{
    Task<NetpulseEventRecord?> FindAsync(string eventId, CancellationToken ct);

    Task AddAsync(NetpulseEventRecord record, CancellationToken ct);

    Task MarkProcessedAsync(string eventId, string? incidentId, string? assetId, CancellationToken ct);

    /// <summary>Marca fallo y devuelve el número de intentos acumulados.</summary>
    Task<int> MarkFailedAsync(string eventId, string error, CancellationToken ct);

    Task MarkDeadAsync(string eventId, string error, CancellationToken ct);
}

/// <summary>Activo de la CMDB asociado a un dispositivo de NetPulse.</summary>
public sealed record NetpulseAsset(
    string Id,
    string? Name,
    string? Site,
    string? Criticality);

public interface IAssetResolver
{
    Task<NetpulseAsset?> FindByExternalIdAsync(string externalId, CancellationToken ct);
}

/// <summary>Referencia mínima al incidente de HelpDesk.</summary>
public sealed record IncidentRef(string Id, string Number, string Status);

public interface IIncidentService
{
    Task<IncidentRef?> FindOpenByCorrelationAsync(string incidentKey, CancellationToken ct);

    Task<IncidentRef> CreateAsync(NetpulseEvent evt, NetpulseAsset? asset, CancellationToken ct);

    Task AddUpdateAsync(IncidentRef incident, NetpulseEvent evt, CancellationToken ct);

    Task MarkRecoveredAsync(IncidentRef incident, NetpulseEvent evt, CancellationToken ct);
}

public sealed record NetpulseNotification(
    string EventId,
    string EventType,
    string State,
    string IncidentId,
    string? AssetId,
    string Priority);

public interface IRealtimeNotifier
{
    Task NotifyAsync(NetpulseNotification notification, CancellationToken ct);
}
