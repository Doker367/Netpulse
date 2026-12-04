using System.Net.Http.Json;
using HelpDesk.Modules.NetpulseIntegration.Contracts;

namespace HelpDesk.Modules.NetpulseIntegration.Infrastructure;

/// <summary>Cliente tipado para la API de lectura de NetPulse.</summary>
public sealed class NetpulseClient
{
    private readonly HttpClient _http;

    public NetpulseClient(HttpClient http)
    {
        _http = http;
    }

    public Task<NetpulseHealthDto?> GetHealthAsync(CancellationToken ct = default) =>
        _http.GetFromJsonAsync<NetpulseHealthDto>(
            "api/integrations/netpulse/v1/health",
            NetpulseJson.Options,
            ct);

    public Task<NetpulseDevicePageDto?> GetDevicesAsync(
        string? group = null,
        string? type = null,
        string? query = null,
        int limit = 50,
        int offset = 0,
        CancellationToken ct = default)
    {
        var parameters = new List<string> { $"limit={limit}", $"offset={offset}" };
        if (!string.IsNullOrWhiteSpace(group))
        {
            parameters.Add($"group={Uri.EscapeDataString(group)}");
        }

        if (!string.IsNullOrWhiteSpace(type))
        {
            parameters.Add($"type={Uri.EscapeDataString(type)}");
        }

        if (!string.IsNullOrWhiteSpace(query))
        {
            parameters.Add($"q={Uri.EscapeDataString(query)}");
        }

        return _http.GetFromJsonAsync<NetpulseDevicePageDto>(
            $"api/integrations/netpulse/v1/devices?{string.Join("&", parameters)}",
            NetpulseJson.Options,
            ct);
    }

    public Task<NetpulseDeviceDto?> GetDeviceAsync(string externalId, CancellationToken ct = default) =>
        _http.GetFromJsonAsync<NetpulseDeviceDto>(
            $"api/integrations/netpulse/v1/devices/{Uri.EscapeDataString(externalId)}",
            NetpulseJson.Options,
            ct);

    public Task<NetpulseDeviceStatusDto?> GetDeviceStatusAsync(
        string externalId,
        CancellationToken ct = default) =>
        _http.GetFromJsonAsync<NetpulseDeviceStatusDto>(
            $"api/integrations/netpulse/v1/devices/{Uri.EscapeDataString(externalId)}/status",
            NetpulseJson.Options,
            ct);

    public Task<NetpulseDeviceMetricsDto?> GetDeviceMetricsAsync(
        string externalId,
        double hours = 6,
        CancellationToken ct = default) =>
        _http.GetFromJsonAsync<NetpulseDeviceMetricsDto>(
            $"api/integrations/netpulse/v1/devices/{Uri.EscapeDataString(externalId)}/metrics?hours={hours}",
            NetpulseJson.Options,
            ct);

    public Task<NetpulseEventPageDto?> GetDeviceEventsAsync(
        string externalId,
        int limit = 50,
        string? before = null,
        CancellationToken ct = default)
    {
        var path = $"api/integrations/netpulse/v1/devices/{Uri.EscapeDataString(externalId)}/events?limit={limit}";
        if (!string.IsNullOrWhiteSpace(before))
        {
            path += $"&before={Uri.EscapeDataString(before)}";
        }

        return _http.GetFromJsonAsync<NetpulseEventPageDto>(path, NetpulseJson.Options, ct);
    }
}
