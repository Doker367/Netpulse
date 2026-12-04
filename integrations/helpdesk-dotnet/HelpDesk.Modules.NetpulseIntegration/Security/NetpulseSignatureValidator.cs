using System.Globalization;
using System.Security.Cryptography;
using System.Text;

namespace HelpDesk.Modules.NetpulseIntegration.Security;

/// <summary>Valida la firma HMAC-SHA256 del webhook de NetPulse.</summary>
public static class NetpulseSignatureValidator
{
    public static bool TryValidate(
        string secret,
        string timestampHeader,
        ReadOnlySpan<byte> body,
        string signatureHeader,
        int replayWindowSeconds,
        DateTimeOffset now,
        out string? error)
    {
        error = null;

        if (string.IsNullOrWhiteSpace(secret))
        {
            error = "Secreto HMAC no configurado";
            return false;
        }

        if (!long.TryParse(timestampHeader, NumberStyles.Integer, CultureInfo.InvariantCulture, out var unix))
        {
            error = "X-NetPulse-Timestamp inválido";
            return false;
        }

        DateTimeOffset sentAt;
        try
        {
            sentAt = DateTimeOffset.FromUnixTimeSeconds(unix);
        }
        catch (ArgumentOutOfRangeException)
        {
            error = "X-NetPulse-Timestamp fuera de rango";
            return false;
        }

        if ((now - sentAt).Duration() > TimeSpan.FromSeconds(Math.Max(1, replayWindowSeconds)))
        {
            error = "Timestamp fuera de la ventana anti-replay";
            return false;
        }

        const string prefix = "v1=";
        if (!signatureHeader.StartsWith(prefix, StringComparison.Ordinal))
        {
            error = "Esquema de firma no soportado";
            return false;
        }

        var provided = signatureHeader[prefix.Length..].Trim();
        if (provided.Length != 64)
        {
            error = "Firma con longitud inválida";
            return false;
        }

        var prefixBytes = Encoding.UTF8.GetBytes($"{unix}.");
        var data = new byte[prefixBytes.Length + body.Length];
        prefixBytes.CopyTo(data, 0);
        body.CopyTo(data.AsSpan(prefixBytes.Length));

        using var hmac = new HMACSHA256(Encoding.UTF8.GetBytes(secret));
        var expected = Convert.ToHexString(hmac.ComputeHash(data));
        var providedBytes = Encoding.ASCII.GetBytes(provided.ToUpperInvariant());
        var expectedBytes = Encoding.ASCII.GetBytes(expected);

        if (!CryptographicOperations.FixedTimeEquals(expectedBytes, providedBytes))
        {
            error = "Firma inválida";
            return false;
        }

        return true;
    }
}
