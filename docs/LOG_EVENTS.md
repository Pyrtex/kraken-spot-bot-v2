# Canonical Log Events (v2)

All log lines are single-line JSON objects.

## Common required fields (all events)

- `event` (string)
- `timestamp` (ISO-8601 UTC)
- `level` (`DEBUG|INFO|WARNING|ERROR`)
- `environment` (`dev|staging|prod|unknown`)
- `payload` (object)

Recommended common payload keys:

- `run_id`
- `strategy_preset`
- `symbol` (when applicable)
- `decision_id` (for deterministic decision chains)

## Event catalog (canonical names)

### Bootstrap / config
- `ENV_BOOTSTRAP`
  - payload required: `exchange`, `routing_mode`, `preset`
- `CONFIG_FINAL`
  - payload required: `strategy_preset`, `legacy_preset_detected`, `control_mode`
- `CONFIG_ERROR`
  - payload required: `error`, `key`

### Control plane
- `CONTROL_FINAL`
  - payload required: `state`, `source`, `strategy_preset`

### Universe / rotation
- `ROTATION_SELECTED`
  - payload required: `core_pairs`, `dynamic_pairs`, `dynamic_count`, `selection_reason`

### Scheduler / MTF
- `MTF_DUE`
  - payload required: `timeframe`, `slot`, `primary_tf`, `early_margin_s`, `late_margin_s`

### Risk / rejection
- `REJECTION_SUMMARY`
  - payload required: `window`, `count`, `top_reasons`
- `REJECTION_DETAILS`
  - payload required: `symbol`, `rule_id`, `reason`, `decision_id`

### Exit engine / execution
- `EXIT_DECISION`
  - payload required: `symbol`, `reason`, `priority_stage`, `decision_id`
- `ORDER_PLACED`
  - payload required: `symbol`, `side`, `qty`, `order_type`, `client_order_id`
- `ORDER_REJECTED`
  - payload required: `symbol`, `reason`, `exchange_code`, `client_order_id`
- `ORDER_FILLED`
  - payload required: `symbol`, `side`, `qty`, `avg_price`, `client_order_id`

### Persistence / recovery
- `STATE_SAVED`
  - payload required: `file`, `version`, `bytes`
- `STATE_RESTORED`
  - payload required: `file`, `version`, `restored_at`

## Event hygiene rules

- Event names are uppercase snake case.
- No multiline payloads/log lines.
- Unknown events should fail CI when `qa.fail_on_unknown_event=true`.
- PII/secrets must never appear in payloads.
