using HelpDesk.Modules.NetpulseIntegration.Security;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.Filters;
using Microsoft.Extensions.Options;

namespace HelpDesk.Modules.NetpulseIntegration.Security;

public static class NetpulseHttpItems
{
    public const string RawBody = "Netpulse.RawBody";
    public const string EventId = "Netpulse.EventId";
    public const string KeyId = "Netpulse.KeyId";
}

/// <summary>
/// Filtro de autorización que valida las cabeceras y la firma HMAC antes
/// de que el controlador deserialice el cuerpo.
/// </summary>
public sealed class NetpulseHmacFilter : IAsyncAuthorizationFilter
{
    private readonly NetpulseOptions _options;

    public NetpulseHmacFilter(IOptions<NetpulseOptions> options)
    {
        _options = options.Value;
    }

    public async Task OnAuthorizationAsync(AuthorizationFilterContext context)
    {
        var request = context.HttpContext.Request;

        if (!_options.Enabled)
        {
            context.Result = new NotFoundResult();
            return;
        }

        if (request.ContentType is null ||
            !request.ContentType.StartsWith("application/json", StringComparison.OrdinalIgnoreCase))
        {
            context.Result = Fail(StatusCodes.Status415UnsupportedMediaType, "Content-Type debe ser application/json");
            return;
        }

        if (request.ContentLength is { } contentLength && contentLength > _options.MaxBodyBytes)
        {
            context.Result = Fail(StatusCodes.Status413PayloadTooLarge, "Payload demasiado grande");
            return;
        }

        request.EnableBuffering();
        using var buffer = new MemoryStream();
        await request.Body.CopyToAsync(buffer, context.HttpContext.RequestAborted);
        if (buffer.Length > _options.MaxBodyBytes)
        {
            context.Result = Fail(StatusCodes.Status413PayloadTooLarge, "Payload demasiado grande");
            return;
        }

        request.Body.Position = 0;
        var body = buffer.ToArray();

        var eventId = request.Headers["X-NetPulse-Event-Id"].ToString().Trim();
        var timestamp = request.Headers["X-NetPulse-Timestamp"].ToString().Trim();
        var keyId = request.Headers["X-NetPulse-Key-Id"].ToString().Trim();
        var signature = request.Headers["X-NetPulse-Signature"].ToString().Trim();

        if (string.IsNullOrWhiteSpace(eventId) ||
            string.IsNullOrWhiteSpace(timestamp) ||
            string.IsNullOrWhiteSpace(keyId) ||
            string.IsNullOrWhiteSpace(signature))
        {
            context.Result = Fail(StatusCodes.Status401Unauthorized, "Cabeceras de firma incompletas");
            return;
        }

        if (!_options.Secrets.TryGetValue(keyId, out var secret) || string.IsNullOrWhiteSpace(secret))
        {
            context.Result = Fail(StatusCodes.Status401Unauthorized, "Key id desconocido");
            return;
        }

        if (!NetpulseSignatureValidator.TryValidate(
                secret,
                timestamp,
                body,
                signature,
                _options.ReplayWindowSeconds,
                DateTimeOffset.UtcNow,
                out var error))
        {
            context.Result = Fail(StatusCodes.Status401Unauthorized, error ?? "Firma inválida");
            return;
        }

        context.HttpContext.Items[NetpulseHttpItems.RawBody] = body;
        context.HttpContext.Items[NetpulseHttpItems.EventId] = eventId;
        context.HttpContext.Items[NetpulseHttpItems.KeyId] = keyId;
    }

    private static ObjectResult Fail(int statusCode, string message) =>
        new(new { error = message }) { StatusCode = statusCode };
}
