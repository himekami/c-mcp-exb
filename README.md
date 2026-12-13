# c-mcp-exb

Standalone MCP server for **ArcGIS Enterprise 12.1** and **ArcGIS Experience Builder 1.22**. Uses Portal and Map/Feature service REST only; analysis and infographics run locally; feature records are not returned to the LLM in tool outputs.

Design: [docs/DESIGN.md](docs/DESIGN.md)

## Requirements

- Python 3.10+
- Network access to your ArcGIS Enterprise portal

## Install

```bash
cd c-mcp-exb
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
```

## Environment

| Variable | Description |
|----------|-------------|
| `ARCGIS_PORTAL_URL` | Portal URL, e.g. `https://host/portal` |
| `ARCGIS_USERNAME` / `ARCGIS_PASSWORD` | Built-in user auth |
| `ARCGIS_TOKEN` | Optional short-lived token instead of user/password |
| `ARCGIS_MCP_GUARDRAILS` | Path to guardrails YAML (default: `config/guardrails.yaml`) |

Copy `config/guardrails.example.yaml` and set `allowed_portal_hosts` for production.

## Run

After install, use the **CLI**. By default the MCP server listens on **Streamable HTTP** (TCP):

```bash
arcgis-exb-mcp
# http://127.0.0.1:8000/mcp
```

Equivalent:

```bash
c-mcp-exb serve
python -m arcgis_exb_mcp serve
```

### MCP HTTP (default)

| Setting | Default |
|---------|---------|
| Host | `127.0.0.1` (`mcp_server.host` in guardrails) |
| Port | **`8000`** (`mcp_server.port`) |
| Path | `/mcp` |

```bash
arcgis-exb-mcp serve --host 0.0.0.0 --port 8080
```

### MCP stdio (Cursor)

```bash
arcgis-exb-mcp serve --transport stdio
```

### Other CLI options

```bash
arcgis-exb-mcp serve --guardrails config/guardrails.yaml
arcgis-exb-mcp serve --no-exb-bridge
arcgis-exb-mcp serve --exb-bridge-host 127.0.0.1 --exb-bridge-port 8765
arcgis-exb-mcp version
```

## Cursor MCP configuration

```json
{
  "mcpServers": {
    "arcgis-exb": {
      "command": "arcgis-exb-mcp",
      "args": ["serve", "--transport", "stdio"],
      "cwd": "C:\\Users\\AzmiBinAbdulRahman\\ai\\c-mcp-exb",
      "env": {
        "PYTHONPATH": "src",
        "ARCGIS_PORTAL_URL": "https://your-host/portal",
        "ARCGIS_USERNAME": "${ARCGIS_USERNAME}",
        "ARCGIS_PASSWORD": "${ARCGIS_PASSWORD}",
        "ARCGIS_MCP_GUARDRAILS": "config/guardrails.yaml"
      }
    }
  }
}
```

## Experience Builder bridge (optional)

For live map actions, simulation graphics, and animation playback, add the widget under `exb-bridge/` to your ExB 1.22 developer edition `client/your-extensions` folder, configure the WebSocket URL and bridge token from `session_connect_enterprise`, then call `session_attach_bridge`.

Default WebSocket: `ws://127.0.0.1:8765`

## Logs

Rotating log file path is set in guardrails (`logging.log_file`, default `logs/arcgis-exb-mcp.log`).

## Tests

```bash
pytest
```