using HelpDesk.Modules.NetpulseIntegration.Contracts;

namespace HelpDesk.Modules.NetpulseIntegration.Application;

/// <summary>Reglas de prioridad de ejemplo. Ajustar a la matriz real de HelpDesk.</summary>
public static class NetpulsePriorityMapper
{
    public static string Map(NetpulseEvent evt, NetpulseAsset? asset)
    {
        if (evt.State == NetpulseStates.Recovered)
        {
            return NetpulsePriorities.P3;
        }

        if (evt.EventType is NetpulseEventTypes.DeviceDown
            or NetpulseEventTypes.SiteUnreachable
            or NetpulseEventTypes.SecurityAlert)
        {
            return NetpulsePriorities.P1;
        }

        if (evt.Severity == NetpulseSeverities.Critical)
        {
            return NetpulsePriorities.P1;
        }

        var criticalAsset = asset?.Criticality is "critical" or "core" or "p1";
        if (evt.EventType is NetpulseEventTypes.HighCpu
            or NetpulseEventTypes.HighMemory
            or NetpulseEventTypes.PacketLossHigh)
        {
            return criticalAsset ? NetpulsePriorities.P1 : NetpulsePriorities.P2;
        }

        return NetpulsePriorities.P3;
    }
}
