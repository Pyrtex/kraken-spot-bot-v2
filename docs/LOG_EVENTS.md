# Canonical Log Events (v2)

All log lines are single-line JSON objects.

## Common required fields (all events)

- `event` (string)
- `timestamp` (ISO-8601 UTC)
- `level` (`DEBUG|INFO|WARNING|ERROR`)
- `environment` (`dev|staging|prod|unknown`)
- `payload` (object)

## Event catalog (canonical names)

### Bootstrap / config
- `ENV_BOOTSTRAP`
  - payload required: `dotenv_loaded`, `env_path`, `overrides_path`, `strict_config`
- `CONFIG_FINAL`
  - payload required: `effective_config` (redacted snapshot)
- `CONFIG_ERROR`
  - payload required: `reason`, `details`

### Control plane
- `CONTROL_INPUTS`
  - payload required: `strategy_preset`, `manual_override`, `emergency_halt`
- `CONTROL_FINAL`
  - payload required: `effective_state`, `effective_preset`, `source`

## Event hygiene rules

- Event names are uppercase snake case.
- No multiline payloads/log lines.
- `CONFIG_FINAL` must be redacted before emission.
- PII/secrets must never appear in payloads.
