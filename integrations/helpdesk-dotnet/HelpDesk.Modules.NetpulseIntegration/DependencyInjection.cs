using System.Net.Http.Headers;
using HelpDesk.Modules.NetpulseIntegration.Application;
using HelpDesk.Modules.NetpulseIntegration.Infrastructure;
using HelpDesk.Modules.NetpulseIntegration.Security;
using HelpDesk.Modules.NetpulseIntegration.Worker;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Options;

namespace HelpDesk.Modules.NetpulseIntegration;

public static class DependencyInjection
{
    /// <summary>
    /// Registra opciones, filtro HMAC, store EF, procesador, job y cliente.
    /// HelpDesk debe registrar además IAssetResolver, IIncidentService e
    /// IRealtimeNotifier, y exponer su DbContext como DbContext.
    /// </summary>
    public static IServiceCollection AddNetpulseIntegration(
        this IServiceCollection services,
        IConfiguration configuration)
    {
        services.Configure<NetpulseOptions>(
            configuration.GetSection(NetpulseOptions.SectionName));

        services.AddScoped<NetpulseHmacFilter>();
        services.AddScoped<INetpulseEventStore, NetpulseEventStore>();
        services.AddScoped<NetpulseEventProcessor>();
        services.AddScoped<ProcessNetpulseEventJob>();

        services.AddHttpClient<NetpulseClient>((sp, http) =>
        {
            var options = sp.GetRequiredService<IOptions<NetpulseOptions>>().Value;
            if (!string.IsNullOrWhiteSpace(options.BaseUrl))
            {
                http.BaseAddress = new Uri(options.BaseUrl, UriKind.Absolute);
            }

            if (!string.IsNullOrWhiteSpace(options.ApiKey))
            {
                http.DefaultRequestHeaders.Authorization =
                    new AuthenticationHeaderValue("Bearer", options.ApiKey);
            }

            http.Timeout = TimeSpan.FromSeconds(15);
        });

        return services;
    }
}
