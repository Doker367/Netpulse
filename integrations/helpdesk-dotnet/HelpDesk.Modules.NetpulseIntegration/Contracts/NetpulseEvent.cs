using System.Text.Json.Serialization;

namespace HelpDesk.Modules.NetpulseIntegration.Contracts;

/// <summary>Evento v1 emitido por NetPulse.</summary>
public sealed class NetpulseEvent
{
    [JsonPropertyName("schemaVersion")]
    public string SchemaVersion { get; init; } = "1.0";

    [JsonPropertyName("eventId")]
    public string EventId { get; init; } = string.Empty;

    [JsonPropertyName("source")]
    public string Source { get; init; } = "NetPulse";

    [JsonPropertyName("eventType")]
    public string EventType { get; init; } = string.Empty;

    [JsonPropertyName("state")]
    public string State { get; init; } = NetpulseStates.Active;

    [JsonPropertyName("occurredAt")]
    public DateTimeOffset OccurredAt { get; init; }

    [JsonPropertyName("severity")]
    public string Severity { get; init; } = NetpulseSeverities.Warning;

    [JsonPropertyName("device")]
    public NetpulseDevice Device { get; init; } = new();

    [JsonPropertyName("details")]
    public NetpulseDetails Details { get; init; } = new();

    [JsonPropertyName("correlation")]
    public NetpulseCorrelation Correlation { get; init; } = new();
}

public sealed class NetpulseDevice
{
    [JsonPropertyName("externalId")]
    public string ExternalId { get; init; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;

    [JsonPropertyName("ipAddress")]
    public string? IpAddress { get; init; }

    [JsonPropertyName("type")]
    public string Type { get; init; } = "unknown";

    [JsonPropertyName("site")]
    public string? Site { get; init; }

    [JsonPropertyName("driver")]
    public string? Driver { get; init; }

    [JsonPropertyName("protocol")]
    public string? Protocol { get; init; }
}

public sealed class NetpulseDetails
{
    [JsonPropertyName("protocol")]
    public string? Protocol { get; init; }

    [JsonPropertyName("message")]
    public string Message { get; init; } = string.Empty;

    [JsonPropertyName("alertName")]
    public string? AlertName { get; init; }

    [JsonPropertyName("fingerprint")]
    public string? Fingerprint { get; init; }

    [JsonPropertyName("lastSuccessfulCheck")]
    public DateTimeOffset? LastSuccessfulCheck { get; init; }

    [JsonPropertyName("durationSeconds")]
    public int? DurationSeconds { get; init; }

    [JsonPropertyName("minutesWithoutContact")]
    public int? MinutesWithoutContact { get; init; }

    [JsonPropertyName("reason")]
    public string? Reason { get; init; }

    [JsonPropertyName("collectorId")]
    public string? CollectorId { get; init; }

    [JsonPropertyName("labels")]
    public Dictionary<string, string> Labels { get; init; } = new(StringComparer.Ordinal);
}

public sealed class NetpulseCorrelation
{
    [JsonPropertyName("incidentKey")]
    public string IncidentKey { get; init; } = string.Empty;

    [JsonPropertyName("relatedEventId")]
    public string? RelatedEventId { get; init; }
}
