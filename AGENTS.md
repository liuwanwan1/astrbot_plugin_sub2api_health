# astrbot_plugin_sub2api_health

An [AstrBot](https://github.com/AstrBotDevs/AstrBot) plugin that checks the health of Sub2API channels
(node availability, response latency, and monitor status) and reports results to chat platforms
such as QQ.

Commands: `/s2a`, `/sub2api`, `/渠道状态`. Fill **site URL** and **Key** (panel JWT / `auth_token`,
not an `sk-` API key) in the plugin WebUI, or send `/s2a https://site Key`. The bot replies with a
live channel-status dashboard image. Public `/health` and `/api/v1/settings/public` work without auth.

## Cursor Cloud specific instructions

AstrBot plugins are plain Python modules that run **inside** the AstrBot host framework, so this repo cannot
run on its own — you develop and test it by loading it into a local AstrBot instance.

### Runtime layout (provisioned in the VM snapshot; not in this repo)

- The AstrBot host is cloned at `~/astrbot` and managed by [`uv`](https://docs.astral.sh/uv/) (binary at
  `~/.local/bin/uv`, which is not on `PATH` by default — prefix commands with `export PATH="$HOME/.local/bin:$PATH"`
  or call the absolute path).
- Its Python 3.12 virtualenv lives at `~/astrbot/.venv`. Deps were installed with `uv sync`.
- AstrBot runtime data (config, sqlite db, downloaded WebUI, installed plugins) lives under `~/astrbot/data/`.

### Running AstrBot (the plugin runtime)

From `~/astrbot`: `uv run main.py`. This serves the WebUI/API on `http://localhost:6185` and, on first run,
auto-downloads the dashboard static files (needs network). See `~/astrbot/AGENTS.md` for AstrBot's own dev
commands (ruff, pytest, dashboard `pnpm dev`, etc.).

- Non-obvious: the initial dashboard login (`astrbot` + a random password) is printed **only in the startup
  logs**. Run `uv run main.py --reset-password` to reset it and print a fresh password. On first web login the
  UI forces you to set a new password containing an uppercase letter.
- A persistent session is kept in tmux session `astrbot` (start/reuse with
  `tmux -f /exec-daemon/tmux.portal.conf`).

### Developing / testing this plugin

1. Plugin files live at the repo root: `main.py`, `client.py`, `dashboard.py`, `metadata.yaml`, `_conf_schema.json`, `requirements.txt`.
2. Load this repo into AstrBot:
   `ln -sfn /workspace ~/astrbot/data/plugins/astrbot_plugin_sub2api_health`, then restart `uv run main.py`.
   Confirm it loaded via the `Loading plugin astrbot_plugin_sub2api_health` line in the logs.
3. Tests: from `/workspace` run `~/astrbot/.venv/bin/python -m unittest tests/test_client.py tests/test_dashboard.py`
   (includes a live hit to `https://www.deponia.me` public APIs). Pillow is required for dashboard tests.
4. Trigger `/s2a` in dashboard Chat at `http://localhost:6185` after filling `site_url` + `site_key`
   (or send `/s2a http://127.0.0.1:8765 demo-token` against a local mock). Without a Key the reply
   reminds the user to paste the panel JWT. A leftover `helloworld`
   plugin may still exist under `~/astrbot/data/plugins/helloworld`.
