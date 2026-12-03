using System.Text.Json.Serialization;

namespace HelpDesk.Modules.NetpulseIntegration.Contracts;

public sealed class NetpulseHealthDto
{
    [JsonPropertyName("status")]
    public string Status { get; init; } = string.Empty;

    [JsonPropertyName("enabled")]
    public bool Enabled { get; init; }

    [JsonPropertyName("configured")]
    public bool Configured { get; init; }

    [JsonPropertyName("outbox")]
    public Dictionary<string, int> Outbox { get; init; } = new();
}

public sealed class NetpulseDeviceDto
{
    [JsonPropertyName("externalId")]
    public string ExternalId { get; init; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; init; } = string.Empty;

    [JsonPropertyName("ipAddress")]
    public string? IpAddress { get; init; }

    [JsonPropertyName("type")]
    public string Type { get; init; } = string.Empty;

    [JsonPropertyName("site")]
    public string? Site { get; init; }

    [JsonPropertyName("driver")]
    public string? Driver { get; init; }

    [JsonPropertyName("protocol")]
    public string? Protocol { get; init; }

    [JsonPropertyName("tags")]
    public List<string> Tags { get; init; } = new();

    [JsonPropertyName("description")]
    public string Description { get; init; } = string.Empty;
}

public sealed class NetpulseDevicePageDto
{
    [JsonPropertyName("items")]
    public List<NetpulseDeviceDto> Items { get; init; } = new();

    [JsonPropertyName("total")]
    public int Total { get; init; }
}

public sealed class NetpulseDeviceStatusDto
{
    [JsonPropertyName("externalId")]
    public string ExternalId { get; init; } = string.Empty;

    [JsonPropertyName("online")]
    public bool? Online { get; init; }

    [JsonPropertyName("latencyMs")]
    public double? LatencyMs { get; init; }

    [JsonPropertyName("checkedAt")]
    public DateTimeOffset? CheckedAt { get; init; }

    [JsonPropertyName("stale")]
    public bool Stale { get; init; }
}

public sealed class NetpulseMetricSampleDto
{
    [JsonPropertyName("ts")]
    public double Timestamp { get; init; }

    [JsonPropertyName("cpu")]
    public double? Cpu { get; init; }

    [JsonPropertyName("memory_percent")]
    public double? MemoryPercent { get; init; }

    [JsonPropertyName("latency_ms")]
    public double? LatencyMs { get; init; }

    [JsonPropertyName("packet_loss")]
    public double? PacketLoss { get; init; }

    [JsonPropertyName("online")]
    public bool? Online { get; init; }
}

public sealed class NetpulseDeviceMetricsDto
{
    [JsonPropertyName("externalId")]
    public string ExternalId { get; init; } = string.Empty;

    [JsonPropertyName("hours")]
    public double Hours { get; init; }

    [JsonPropertyName("samples")]
    public List<NetpulseMetricSampleDto> Samples { get; init; } = new();

    [JsonPropertyName("latest")]
    public NetpulseMetricSampleDto? Latest { get; init; }
}

public sealed class NetpulseEventSummaryDto
{
    [JsonPropertyName("eventId")]
    public string EventId { get; init; } = string.Empty;

    [JsonPropertyName("eventType")]
    public string EventType { get; init; } = string.Empty;

    [JsonPropertyName("state")]
    public string State { get; init; } = string.Empty;

    [JsonPropertyName("severity")]
    public string Severity { get; init; } = string.Empty;

    [JsonPropertyName("occurredAt")]
    public DateTimeOffset OccurredAt { get; init; }

    [JsonPropertyName("incidentKey")]
    public string IncidentKey { get; init; } = string.Empty;

    [JsonPropertyName("status")]
    public string Status { get; init; } = string.Empty;

    [JsonPropertyName("attempts")]
    public int Attempts { get; init; }

    [JsonPropertyName("createdAt")]
    public DateTimeOffset CreatedAt { get; init; }

    [JsonPropertyName("sentAt")]
    public DateTimeOffset? SentAt { get; init; }

    [JsonPropertyName("lastError")]
    public string? LastError { get; init; }
}

public sealed class NetpulseEventPageDto
{
    [JsonPropertyName("items")]
    public List<NetpulseEventSummaryDto> Items { get; init; } = new();

    [JsonPropertyName("nextCursor")]
    public string? NextCursor { get; init; }
}
