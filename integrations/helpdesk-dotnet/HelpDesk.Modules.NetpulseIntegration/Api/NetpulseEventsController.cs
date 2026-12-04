using System.Security.Cryptography;
using System.Text;
using Hangfire;
using HelpDesk.Modules.NetpulseIntegration.Application;
using HelpDesk.Modules.NetpulseIntegration.Contracts;
using HelpDesk.Modules.NetpulseIntegration.Security;
using HelpDesk.Modules.NetpulseIntegration.Worker;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc;

namespace HelpDesk.Modules.NetpulseIntegration.Api;

// La autenticación de este endpoint es HMAC, no JWT/cookies. AllowAnonymous
// evita que una FallbackPolicy global lo bloquee antes del filtro HMAC.
[AllowAnonymous]
[ApiController]
[Route("api/integrations/netpulse/v1")]
[ServiceFilter(typeof(NetpulseHmacFilter))]
public sealed class NetpulseEventsController : ControllerBase
{
    private readonly INetpulseEventStore _store;
    private readonly IBackgroundJobClient _jobs;

    public NetpulseEventsController(INetpulseEventStore store, IBackgroundJobClient jobs)
    {
        _store = store;
        _jobs = jobs;
    }

    [HttpPost("events")]
    [RequestSizeLimit(65536)]
    [ProducesResponseType(StatusCodes.Status202Accepted)]
    [ProducesResponseType(StatusCodes.Status200OK)]
    [ProducesResponseType(StatusCodes.Status400BadRequest)]
    [ProducesResponseType(StatusCodes.Status401Unauthorized)]
    [ProducesResponseType(StatusCodes.Status409Conflict)]
    public async Task<IActionResult> Receive(
        [FromBody] NetpulseEvent evt,
        CancellationToken ct)
    {
        var rawBody = HttpContext.Items[NetpulseHttpItems.RawBody] as byte[] ?? [];
        var headerEventId = HttpContext.Items[NetpulseHttpItems.EventId] as string ?? string.Empty;

        if (rawBody.Length == 0)
        {
            return BadRequest(new { error = "Cuerpo vacío" });
        }

        if (!string.Equals(evt.SchemaVersion, "1.0", StringComparison.Ordinal))
        {
            return BadRequest(new { error = $"schemaVersion no soportada: {evt.SchemaVersion}" });
        }

        if (!string.Equals(evt.EventId, headerEventId, StringComparison.Ordinal))
        {
            return BadRequest(new { error = "eventId del header no coincide con el cuerpo" });
        }

        var idempotencyKey = Request.Headers["Idempotency-Key"].ToString().Trim();
        if (!string.Equals(idempotencyKey, evt.EventId, StringComparison.Ordinal))
        {
            return BadRequest(new { error = "Idempotency-Key inválido" });
        }

        var payload = Encoding.UTF8.GetString(rawBody);
        var hash = Convert.ToHexString(SHA256.HashData(rawBody));
        var existing = await _store.FindAsync(evt.EventId, ct);

        if (existing is not null)
        {
            if (string.Equals(existing.PayloadHash, hash, StringComparison.OrdinalIgnoreCase))
            {
                return Ok(new { status = "duplicate", eventId = evt.EventId });
            }

            return Conflict(new
            {
                error = "eventId repetido con payload distinto",
                eventId = evt.EventId,
            });
        }

        await _store.AddAsync(
            new NetpulseEventRecord(
                evt.EventId,
                hash,
                payload,
                "received",
                0,
                null,
                null,
                null),
            ct);

        _jobs.Enqueue<ProcessNetpulseEventJob>(job => job.RunAsync(evt.EventId));

        return Accepted(new { status = "accepted", eventId = evt.EventId });
    }
}
