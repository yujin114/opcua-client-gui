# opcua-client

Simple OPC-UA GUI client built on [asyncua](https://github.com/FreeOpcUa/opcua-asyncio)
and PyQt6.

This is a fork of [FreeOpcUa/opcua-client-gui](https://github.com/FreeOpcUa/opcua-client-gui)
(GPLv3, see [LICENSE](LICENSE)), maintained here for ROBOTIS-move's `rx_poc` project.

![Screenshot](/screenshot.png?raw=true "Screenshot")

PRs welcome for any wished improvements.

## Features

- Connect / disconnect, with automatic reconnect when the transport drops:
  views grey out and a status-bar banner is shown while the supervisor
  re-establishes the session.
- Browse the address space with per-node-type icons.
- Show attributes and references for the selected node.
- Subscribe to variable data changes and to events.
- Write variable values.
- GUI for application certificates and per-server security mode / policy.
- Call methods (with dialog).
- Live-plot subscribed variables (pyqtgraph).
- Persist connection history, the last-browsed node per server, and window
  layout via `QSettings`.
- Context menu with handy helpers: copy NodeId, or copy the full browse path
  so you can paste it into your own code:
  `client.nodes.root.get_child(['0:Objects', '2:MyNode'])`.
- **Cell Status dock** (`rx_poc` fork addition) — reuses the existing OPC UA
  subscription mechanism, no separate connection. When the connected server
  exposes the `rx_opcua_adapter` RX Cell01 nodes (namespace 1: Health, Task,
  Runtime seq, Operation state/id, Invocations, Effects, Alarms, Evidence
  mode), the dock subscribes to them automatically and shows each as a
  color-coded badge (teal = OK, amber = warning, red = fault). Against a
  plain OPC UA server the badges just stay empty — it's not treated as an
  error.

## Usage

1. **Connect** — type an endpoint URL (e.g.
   `opc.tcp://localhost:4840/freeopcua/server/`) in the address bar and click
   **Connect** (or `Actions > Connect`). Previously used addresses are kept
   in the dropdown. If the connection drops, the client auto-reconnects;
   views grey out and a status-bar banner shows progress in the meantime.
2. **Browse** the address space in the tree on the left; selecting a node
   updates the **Attributes** and **References** docks on the right.
3. **Read / write values** from the Attributes dock — edit the `Value` field
   and press Enter to write.
4. **Subscribe** to a variable's data changes or to events from the node's
   context menu (or the corresponding toolbar actions); live updates land in
   the **Subscriptions** / **Events** docks. Right-click a subscribed
   variable and choose **Add to Graph** to live-plot it.
5. **Call methods** via the node's context menu (`Call`), which opens a
   dialog for input arguments and shows the output.
6. **Security** — configure the client's application certificate under
   `Settings > Client Application Certificate`, and set the security
   mode/policy and user credentials per server in the connection dialog
   before connecting.
7. **Cell Status dock** — populates automatically once connected to an
   `rx_opcua_adapter`-backed server; nothing to configure. See Features
   below for what each badge means.
8. Toggle dark mode from `Settings > Dark Mode` (restart required).

## Install

PyQt6 is required. Python 3.14 or newer.

```
pip install opcua-client
opcua-client
```

`pip install opcua-client --upgrade` to update.

## Development

The project uses [`uv`](https://docs.astral.sh/uv/) for environment and build
management.

```
uv sync             # install deps + dev tools into .venv
uv run python app.py
uv run python tests.py           # integration tests need a free port
uv run mypy uaclient uawidgets   # type check
```

After editing any `.ui` or `.qrc` source, run `make` to regenerate
`uaclient/*_ui.py`, `uaclient/theme/breeze_resources.py`, and
`uawidgets/resources.py`. Targets:

- `make` — regenerate UI / resource Python from Qt sources.
- `make run` — launch the GUI.
- `make edit` — open the main `.ui` in Qt Creator.

Cutting a release:

```
uv run python release.py    # bumps pyproject.toml, tags, uv build, uv publish
```

`asyncua` is currently consumed via a local path source
(`[tool.uv.sources] asyncua = { path = "../opcua-asyncio", editable = true }`)
because the 2.x line is still in pre-release. Drop the source entry once
`asyncua>=2.0` is on PyPI.

## TODO

- History read.
