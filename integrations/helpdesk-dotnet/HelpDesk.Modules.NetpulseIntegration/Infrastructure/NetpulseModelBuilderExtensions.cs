using Microsoft.EntityFrameworkCore;

namespace HelpDesk.Modules.NetpulseIntegration.Infrastructure;

public static class NetpulseModelBuilderExtensions
{
    /// <summary>
    /// Añadir en <c>OnModelCreating</c>: <c>modelBuilder.ConfigureNetpulseIntegration();</c>
    /// </summary>
    public static ModelBuilder ConfigureNetpulseIntegration(this ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<NetpulseEventEntity>(entity =>
        {
            entity.ToTable("netpulse_events");
            entity.HasKey(x => x.EventId);
            entity.Property(x => x.EventId).HasMaxLength(64).IsRequired();
            entity.Property(x => x.EventType).HasMaxLength(64).IsRequired();
            entity.Property(x => x.PayloadHash).HasMaxLength(64).IsRequired();
            entity.Property(x => x.Payload).HasColumnType("text").IsRequired();
            entity.Property(x => x.Status).HasMaxLength(32).IsRequired();
            entity.Property(x => x.LastError).HasMaxLength(1000);
            entity.Property(x => x.IncidentId).HasMaxLength(64);
            entity.Property(x => x.AssetId).HasMaxLength(64);
            entity.HasIndex(x => x.ReceivedAt);
            entity.HasIndex(x => new { x.Status, x.ReceivedAt });
        });

        return modelBuilder;
    }
}
