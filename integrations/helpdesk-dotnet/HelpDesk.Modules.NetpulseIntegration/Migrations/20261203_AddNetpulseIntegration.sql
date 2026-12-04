-- Migración sugerida para PostgreSQL.
-- Ajustar nombres/tipos si el proyecto usa otra convención de EF Core.

CREATE TABLE IF NOT EXISTS netpulse_events (
    "EventId" varchar(64) NOT NULL,
    "EventType" varchar(64) NOT NULL,
    "PayloadHash" varchar(64) NOT NULL,
    "Payload" text NOT NULL,
    "Status" varchar(32) NOT NULL,
    "Attempts" integer NOT NULL DEFAULT 0,
    "LastError" varchar(1000) NULL,
    "IncidentId" varchar(64) NULL,
    "AssetId" varchar(64) NULL,
    "ReceivedAt" timestamptz NOT NULL,
    "ProcessedAt" timestamptz NULL,
    CONSTRAINT "PK_netpulse_events" PRIMARY KEY ("EventId")
);

CREATE INDEX IF NOT EXISTS "IX_netpulse_events_ReceivedAt"
    ON netpulse_events ("ReceivedAt");

CREATE INDEX IF NOT EXISTS "IX_netpulse_events_Status_ReceivedAt"
    ON netpulse_events ("Status", "ReceivedAt");
