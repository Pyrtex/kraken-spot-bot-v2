# Runbook — Kraken Spot Bot v2

## 1) Local development run

From repository root:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -U pip pytest
python -m bot.main
pytest -q
```

Expected behavior now:

Supported presets for all environments: `AUTO`, `SCALPING`, `TEST`.
- `python -m bot.main` emits `ENV_BOOTSTRAP` as single-line JSON.
- `pytest -q` passes contract/schema tests.

## 2) Server deploy outline

Target path and service naming are fixed for v2.

### 2.1 Provision and clone

```bash
sudo mkdir -p /opt/trade-bot-v2
sudo chown -R $USER:$USER /opt/trade-bot-v2
git clone <repo-url> /opt/trade-bot-v2
cd /opt/trade-bot-v2
```

### 2.2 Virtual environment

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -U pip
# install project deps when requirements are added
```

### 2.3 Systemd service (`kraken-bot-v2`)

Create `/etc/systemd/system/kraken-bot-v2.service`:

```ini
[Unit]
Description=Kraken Spot Bot v2
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/trade-bot-v2
ExecStart=/opt/trade-bot-v2/.venv/bin/python -m bot.main
Restart=always
RestartSec=5
User=ubuntu
Group=ubuntu
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
```

Then:

```bash
sudo systemctl daemon-reload
sudo systemctl enable kraken-bot-v2
sudo systemctl start kraken-bot-v2
sudo systemctl status kraken-bot-v2
journalctl -u kraken-bot-v2 -f
```


### 2.4 Config editing (nano-only)

Edit runtime config on server using nano only:

```bash
nano /opt/trade-bot-v2/.env
nano /opt/trade-bot-v2/data/overrides.json
```

Do not edit code files on the server.

## 3) Operational policy (strict)

- **No manual code edits on server.**
- Server-side edits are limited to config files only, using `nano`.
- All code changes must be made in git, reviewed, and deployed from repository state.

## 4) Restart-safe state files

Ensure writable `data/` exists for JSON state files used by recovery.

```bash
mkdir -p data
```

State files are expected to be machine-managed (no hand editing during normal operations).
