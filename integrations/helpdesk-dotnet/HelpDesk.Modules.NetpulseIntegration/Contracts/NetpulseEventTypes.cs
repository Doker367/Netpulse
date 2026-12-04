namespace HelpDesk.Modules.NetpulseIntegration.Contracts;

public static class NetpulseEventTypes
{
    public const string DeviceDown = "device.down";
    public const string DeviceRecovered = "device.recovered";
    public const string DeviceUnreachable = "device.unreachable";
    public const string InterfaceDown = "interface.down";
    public const string HighCpu = "high.cpu";
    public const string HighMemory = "high.memory";
    public const string PacketLossHigh = "packet.loss.high";
    public const string SecurityAlert = "security.alert";
    public const string BackupFailed = "backup.failed";
    public const string SiteUnreachable = "site.unreachable";
    public const string SiteRecovered = "site.recovered";
}

public static class NetpulseStates
{
    public const string Active = "active";
    public const string Recovered = "recovered";
}

public static class NetpulseSeverities
{
    public const string Critical = "critical";
    public const string Warning = "warning";
    public const string Info = "info";
}

public static class NetpulsePriorities
{
    public const string P1 = "P1";
    public const string P2 = "P2";
    public const string P3 = "P3";
}
