# astrbot_plugin_sub2api_health

An [AstrBot](https://github.com/AstrBotDevs/AstrBot) plugin that checks the health of Sub2API channels
(node availability, response latency, subscription-link validity) and reports results to chat platforms
such as QQ.

> Status: this repository is currently an empty scaffold (only `README.md` + `LICENSE`). The plugin code
> (`main.py`, `metadata.yaml`, optional `requirements.txt`) has not been written yet.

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

1. A plugin directory must contain `main.py` (or `<dir>.py`) with a `@register(...)` `Star` subclass, plus a
   `metadata.yaml`. Declare third-party deps in `requirements.txt` — AstrBot auto-installs them into its venv
   when it loads the plugin.
2. Load this repo into AstrBot by symlinking it into the plugins dir, e.g.
   `ln -s /workspace ~/astrbot/data/plugins/astrbot_plugin_sub2api_health`, then restart `uv run main.py`.
   Confirm it loaded via the `Loading plugin ...` line in the logs.
3. Trigger commands without a real chat platform using the dashboard **Chat** (WebChat) feature at
   `http://localhost:6185`. A minimal `helloworld` plugin lives at `~/astrbot/data/plugins/helloworld` as a
   working smoke-test example (send `/helloworld` in WebChat).
