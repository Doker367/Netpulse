namespace HelpDesk.Modules.NetpulseIntegration.Infrastructure;

/// <summary>Evento recibido, persistido antes de procesarse.</summary>
public sealed class NetpulseEventEntity
{
    public string EventId { get; set; } = string.Empty;
    public string EventType { get; set; } = string.Empty;
    public string PayloadHash { get; set; } = string.Empty;
    public string Payload { get; set; } = string.Empty;
    public string Status { get; set; } = "received";
    public int Attempts { get; set; }
    public string? LastError { get; set; }
    public string? IncidentId { get; set; }
    public string? AssetId { get; set; }
    public DateTimeOffset ReceivedAt { get; set; } = DateTimeOffset.UtcNow;
    public DateTimeOffset? ProcessedAt { get; set; }
}
