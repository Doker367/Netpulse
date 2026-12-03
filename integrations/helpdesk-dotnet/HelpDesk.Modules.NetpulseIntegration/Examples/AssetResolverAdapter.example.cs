using HelpDesk.Modules.NetpulseIntegration.Application;

namespace HelpDesk.Modules.NetpulseIntegration.Examples;

/// <summary>
/// Resuelve el activo de la CMDB por el id externo de NetPulse. Si no existe,
/// devolver null: el procesador crea el incidente sin activo para vinculación
/// manual, sin inventar un activo.
/// </summary>
public sealed class AssetResolverAdapter : IAssetResolver
{
    public Task<NetpulseAsset?> FindByExternalIdAsync(string externalId, CancellationToken ct)
    {
        // TODO: consultar ITAM/CMDB por el identificador de NetPulse.
        // Ejemplo:
        // var asset = await _cmdb.FindByNetpulseIdAsync(externalId, ct);
        // return asset is null ? null : new NetpulseAsset(
        //     asset.Id, asset.Name, asset.Site, asset.Criticality);
        throw new NotImplementedException("Conectar con la CMDB");
    }
}
