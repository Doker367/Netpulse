namespace HelpDesk.Modules.NetpulseIntegration.Security;

/// <summary>Configuración de la integración NetPulse en HelpDesk.</summary>
public sealed class NetpulseOptions
{
    public const string SectionName = "Netpulse";

    public bool Enabled { get; set; } = true;

    /// <summary>Key id que HelpDesk considera actual (solo informativo).</summary>
    public string KeyId { get; set; } = "v1";

    /// <summary>Secretos HMAC por key id. Permite rotar sin caída.</summary>
    public Dictionary<string, string> Secrets { get; set; } = new(StringComparer.Ordinal);

    /// <summary>Ventana anti-replay en segundos.</summary>
    public int ReplayWindowSeconds { get; set; } = 300;

    /// <summary>Tamaño máximo del cuerpo aceptado.</summary>
    public int MaxBodyBytes { get; set; } = 64 * 1024;

    /// <summary>Base URL de NetPulse para consultas de lectura.</summary>
    public string? BaseUrl { get; set; }

    /// <summary>API key np_... con rol viewer.</summary>
    public string? ApiKey { get; set; }
}
