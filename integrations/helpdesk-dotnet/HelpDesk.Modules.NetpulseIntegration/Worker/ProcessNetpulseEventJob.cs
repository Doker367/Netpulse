using Hangfire;
using HelpDesk.Modules.NetpulseIntegration.Application;

namespace HelpDesk.Modules.NetpulseIntegration.Worker;

/// <summary>
/// Job de Hangfire: procesa el evento fuera del request y reintenta con
/// backoff. Tras 5 intentos queda fallido y el evento se marca dead en el
/// store.
/// </summary>
public sealed class ProcessNetpulseEventJob
{
    private readonly NetpulseEventProcessor _processor;

    public ProcessNetpulseEventJob(NetpulseEventProcessor processor)
    {
        _processor = processor;
    }

    [AutomaticRetry(Attempts = 5, OnAttemptsExceeded = AttemptsExceededAction.Fail)]
    public Task RunAsync(string eventId) =>
        _processor.ProcessAsync(eventId, CancellationToken.None);
}
