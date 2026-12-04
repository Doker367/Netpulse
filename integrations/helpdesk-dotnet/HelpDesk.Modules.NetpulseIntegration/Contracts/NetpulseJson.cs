using System.Text.Json;

namespace HelpDesk.Modules.NetpulseIntegration.Contracts;

public static class NetpulseJson
{
    public static readonly JsonSerializerOptions Options = new(JsonSerializerDefaults.Web)
    {
        PropertyNameCaseInsensitive = true,
    };
}
