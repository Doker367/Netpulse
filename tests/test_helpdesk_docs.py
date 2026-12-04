import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_schema_is_valid_json():
    data = json.loads(
        (ROOT / "docs/integrations/netpulse-events.v1.schema.json").read_text()
    )
    assert data["$schema"].startswith("https://json-schema.org/")
    assert data["properties"]["eventType"]["type"] == "string"
    assert "eventId" in data["required"]


def test_env_example_has_helpdesk_block():
    text = (ROOT / ".env.example").read_text()
    assert "NETPULSE_HELPDESK_ENABLED" in text
    assert "NETPULSE_HELPDESK_SECRET" in text


def test_dotnet_kit_has_entrypoints():
    kit = ROOT / "integrations/helpdesk-dotnet/HelpDesk.Modules.NetpulseIntegration"
    assert (kit / "Api/NetpulseEventsController.cs").is_file()
    assert (kit / "Security/NetpulseSignatureValidator.cs").is_file()
    assert (kit / "Application/NetpulseEventProcessor.cs").is_file()
    assert (kit / "Infrastructure/NetpulseEventStore.cs").is_file()
    assert (kit / "Migrations/20261203_AddNetpulseIntegration.sql").is_file()
