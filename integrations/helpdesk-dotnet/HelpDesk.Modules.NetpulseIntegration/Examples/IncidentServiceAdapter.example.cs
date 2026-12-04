using HelpDesk.Modules.NetpulseIntegration.Application;
using HelpDesk.Modules.NetpulseIntegration.Contracts;
using Microsoft.Extensions.Logging;

namespace HelpDesk.Modules.NetpulseIntegration.Examples;

/// <summary>
/// Adaptador de ejemplo. Reemplazar los TODO por las llamadas reales a
/// Incident Management y a la auditoría de HelpDesk.
/// </summary>
public sealed class IncidentServiceAdapter : IIncidentService
{
    private readonly ILogger<IncidentServiceAdapter> _logger;

    public IncidentServiceAdapter(ILogger<IncidentServiceAdapter> logger)
    {
        _logger = logger;
    }

    public Task<IncidentRef?> FindOpenByCorrelationAsync(string incidentKey, CancellationToken ct)
    {
        // TODO: consultar tu repositorio de incidentes por la clave de
        // correlación guardada en el incidente (no por eventId).
        // Ejemplo: return await _incidents.FindOpenByExternalKeyAsync(incidentKey, ct);
        throw new NotImplementedException("Conectar con el repositorio de incidentes");
    }

    public Task<IncidentRef> CreateAsync(NetpulseEvent evt, NetpulseAsset? asset, CancellationToken ct)
    {
        // TODO: crear por el caso de uso existente de Incident Management,
        // asignando prioridad con NetpulsePriorityMapper y guardando
        // evt.Correlation.IncidentKey como clave externa.
        throw new NotImplementedException("Conectar con Incident Management");
    }

    public Task AddUpdateAsync(IncidentRef incident, NetpulseEvent evt, CancellationToken ct)
    {
        // TODO: agregar una actualización (work note) con la evidencia y el
        // eventId; no crear otro incidente.
        throw new NotImplementedException("Agregar actualización al incidente");
    }

    public Task MarkRecoveredAsync(IncidentRef incident, NetpulseEvent evt, CancellationToken ct)
    {
        // TODO: registrar recuperación, mover a estado pendiente de cierre y
        // notificar al técnico. No cerrar automáticamente.
        throw new NotImplementedException("Marcar recuperación del incidente");
    }
}
