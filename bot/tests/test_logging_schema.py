import json

from bot.telemetry.logging import build_bootstrap_event, to_json_line, validate_log_payload_shape


def test_log_schema_shape_for_bootstrap_event():
    event = build_bootstrap_event("dev", payload={"exchange": "kraken"})
    serialized = to_json_line(event)
    payload = json.loads(serialized)

    assert validate_log_payload_shape(payload)
    assert payload["event"] == "ENV_BOOTSTRAP"
    assert isinstance(payload["payload"], dict)
