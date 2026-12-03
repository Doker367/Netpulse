using HelpDesk.Modules.NetpulseIntegration.Application;
using Microsoft.EntityFrameworkCore;

namespace HelpDesk.Modules.NetpulseIntegration.Infrastructure;

/// <summary>
/// Implementación EF Core sobre el DbContext de HelpDesk. El contexto debe
/// tener configurada la entidad con <c>ConfigureNetpulseIntegration()</c>.
/// </summary>
public sealed class NetpulseEventStore : INetpulseEventStore
{
    private readonly DbContext _db;

    public NetpulseEventStore(DbContext db)
    {
        _db = db;
    }

    private DbSet<NetpulseEventEntity> Set => _db.Set<NetpulseEventEntity>();

    public async Task<NetpulseEventRecord?> FindAsync(string eventId, CancellationToken ct)
    {
        var entity = await Set.AsNoTracking()
            .FirstOrDefaultAsync(x => x.EventId == eventId, ct);

        return entity is null
            ? null
            : new NetpulseEventRecord(
                entity.EventId,
                entity.PayloadHash,
                entity.Payload,
                entity.Status,
                entity.Attempts,
                entity.LastError,
                entity.IncidentId,
                entity.AssetId);
    }

    public async Task AddAsync(NetpulseEventRecord record, CancellationToken ct)
    {
        Set.Add(new NetpulseEventEntity
        {
            EventId = record.EventId,
            PayloadHash = record.PayloadHash,
            Payload = record.Payload,
            Status = record.Status,
            Attempts = record.Attempts,
            LastError = record.LastError,
            IncidentId = record.IncidentId,
            AssetId = record.AssetId,
            ReceivedAt = DateTimeOffset.UtcNow,
        });

        await _db.SaveChangesAsync(ct);
    }

    public async Task MarkProcessedAsync(string eventId, string? incidentId, string? assetId, CancellationToken ct)
    {
        var entity = await Set.FirstOrDefaultAsync(x => x.EventId == eventId, ct);
        if (entity is null)
        {
            return;
        }

        entity.Status = "processed";
        entity.IncidentId = incidentId;
        entity.AssetId = assetId;
        entity.ProcessedAt = DateTimeOffset.UtcNow;
        entity.LastError = null;
        await _db.SaveChangesAsync(ct);
    }

    public async Task<int> MarkFailedAsync(string eventId, string error, CancellationToken ct)
    {
        var entity = await Set.FirstOrDefaultAsync(x => x.EventId == eventId, ct);
        if (entity is null)
        {
            return 0;
        }

        entity.Attempts++;
        entity.Status = "failed";
        entity.LastError = Truncate(error);
        await _db.SaveChangesAsync(ct);
        return entity.Attempts;
    }

    public async Task MarkDeadAsync(string eventId, string error, CancellationToken ct)
    {
        var entity = await Set.FirstOrDefaultAsync(x => x.EventId == eventId, ct);
        if (entity is null)
        {
            return;
        }

        entity.Status = "dead";
        entity.LastError = Truncate(error);
        await _db.SaveChangesAsync(ct);
    }

    private static string Truncate(string value) =>
        value.Length <= 1000 ? value : value[..1000];
}
