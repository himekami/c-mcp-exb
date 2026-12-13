# ArcGIS Enterprise 12.1 + Experience Builder 1.22 MCP Server — Design Proposal

**Status:** Draft for approval (no implementation until sign-off)  
**Codename:** `arcgis-exb-mcp`  
**Target platforms:** ArcGIS Enterprise **12.1**, ArcGIS Experience Builder **1.22**  
**Transport:** MCP over **stdio** (primary); optional Streamable HTTP for remote hosts  

---

## 1. Goals and non-goals

### 1.1 Goals

| # | Requirement | Design approach |
|---|-------------|-----------------|
| 1 | Python MCP server | `mcp` SDK (FastMCP), Python 3.10+ |
| 2 | Enterprise + ExB SDKs/APIs | `arcgis` API for Python + Portal/Server REST; ExB app config + action/message model (see §5) |
| 3 | REST only | All data via Portal Sharing REST, FeatureServer/MapServer REST, ImageServer; no DB drivers |
| 4 | No feature records to LLM | Server-side fetch + **local** analysis; tool responses are aggregates, metadata, and asset URIs only |
| 5 | Simulate data changes on web map | **Ephemeral simulation layer** + bridge commands (§6) |
| 6 | Animate data changes | **Keyframe timeline** in session; bridge playback (§7) |
| 7 | Infographics | Local rendering to temp files; expose via MCP **resources** |
| 8 | Statistical analysis | REST `outStatistics` + local `pandas`/`scipy` on bounded local frames |
| 9 | Manipulate map actions | ExB action DSL + command queue to bridge (§8) |
| 10 | No persist | In-memory sessions; optional temp files with TTL; **default deny** on portal writes |
| 11 | Guardrails config | `guardrails.yaml` (§11) |
| 12 | App log file | Rotating file + MCP logging notifications (§12) |

### 1.2 Non-goals (v1)

- Cloning/publishing portal content, editing hosted feature data in production (unless explicitly enabled in guardrails).
- Replacing ExB Builder UI or running Jimu/TypeScript inside the MCP process.
- GeoAnalytics Server distributed jobs (can be a later phase behind guardrails).
- Direct ArcGIS Pro or desktop GIS integration.

---

## 2. Problem statement: server vs browser

**ArcGIS Enterprise** operations fit naturally in a Python MCP server (Portal REST, feature layer query/statistics, map service metadata).

**Experience Builder 1.22** map rendering, message actions, flash/select, and time-aware display run **in the browser** via `jimu-core` and the Map widget. The Python server cannot call `MessageManager.publishMessage()` directly.

**Design decision:** split responsibilities:

```mermaid
flowchart LR
  subgraph host [MCP Host e.g. Cursor]
    LLM[LLM]
  end
  subgraph python [Python MCP Server]
    Tools[Tools / Analysis]
    Session[Ephemeral Session]
    Guard[Guardrails]
    REST[Enterprise REST Client]
  end
  subgraph browser [Experience Builder 1.22 App]
    Bridge[MCP Bridge Widget]
    Map[Map Widget]
  end
  LLM <-->|stdio MCP| Tools
  Tools --> Session
  Tools --> Guard
  Tools --> REST
  REST -->|HTTPS| Enterprise[(ArcGIS Enterprise 12.1)]
  Bridge <-->|WebSocket or SSE| Session
  Bridge --> Map
```

- **Python MCP server:** intelligence, REST, statistics, infographic generation, simulation math, action **planning**.
- **Optional MCP Bridge widget (ExB 1.22):** action **execution** on the live map (zoom, filter, graphics, animation). Delivered as a separate small web extension repo folder, version-pinned to ExB 1.22.

**Approval question A:** Is an optional companion **MCP Bridge** widget acceptable for live map simulate/animate/actions, with a **server-only degraded mode** (JSON action plans + static map snapshots/infographics only)?

---

## 3. High-level architecture

### 3.1 Components

| Component | Technology | Responsibility |
|-----------|------------|----------------|
| `mcp_server` | FastMCP (`mcp`) | Tool/resource/prompt registration, protocol |
| `enterprise_client` | `arcgis.gis.GIS`, layer wrappers | Auth, items, layers, queries |
| `rest_transport` | `httpx` | Low-level REST when API surface is thin |
| `session_store` | In-process dict + asyncio locks | Per-session simulation, queues, caches |
| `analysis_engine` | pandas, numpy, scipy, optional statsmodels | Local stats on bounded data |
| `viz_engine` | matplotlib, Pillow; optional plotly-kaleido | Infographics |
| `exb_config` | JSON schema + validators | Parse/validate ExB `config.json` patterns |
| `bridge_gateway` | FastAPI subset or `websockets` | Session-scoped channel for bridge (optional) |
| `guardrails` | Pydantic models loaded from YAML | Policy enforcement |
| `logging` | `logging` + RotatingFileHandler | App log file |

### 3.2 Authentication (Enterprise 12.1)

Supported modes (config-driven):

1. **Username/password** → `GIS(portal_url, username, password)` (token via Sharing REST).
2. **OAuth client credentials** (if org allows) via REST token endpoint.
3. **API key** (ArcGIS Location Platform / specific services only — not full portal admin).
4. **Existing token** (short-lived; for automation) via env `ARCGIS_TOKEN` — discouraged in prod, allowed in dev behind guardrails.

Credentials live in **environment variables** or OS keychain integration (phase 2); never in MCP tool arguments or log files.

Server URL pattern: `https://{host}/portal` or `https://{host}/arcgis` per deployment; normalized to Sharing REST root.

### 3.3 Version pinning

| Dependency | Version policy |
|------------|----------------|
| Python `arcgis` | `>=2.4.3,<3` (documents Enterprise 12.1 support) |
| MCP SDK | `mcp>=1.28,<2` or `>=2` per your org std |
| ExB bridge widget | `exbVersion: "1.22"` in widget manifest |

### 3.4 Process flows

#### 3.4.1 End-to-end lifecycle

```mermaid
flowchart TB
  subgraph boot [Startup]
    A[Load guardrails.yaml] --> B[Configure rotating app log]
    B --> C[Start MCP stdio server]
    C --> D{bridge.enabled?}
    D -->|yes| E[Start WebSocket gateway]
    D -->|no| F[Enterprise tools only]
  end

  subgraph work [Per MCP session]
    G[session_connect_enterprise] --> H[GIS token + allowed host check]
    H --> I[session_attach_exb_app optional]
    I --> J[session_attach_bridge optional]
    J --> K[Agent calls tools]
    K --> L[session_reset or process exit]
    L --> M[Drop scenarios timelines queues]
    M --> N[Delete temp infographics]
  end

  boot --> work
```

#### 3.4.2 Every tool call (guardrails + privacy)

```mermaid
flowchart LR
  T[MCP tool invocation] --> V[Validate args schema]
  V --> G1{Pre-check guardrails}
  G1 -->|fail| E1[GUARDRAIL_VIOLATION to LLM]
  G1 -->|pass| R[Enterprise REST / local engine]
  R --> G2{Post-check caps}
  G2 -->|fail| E1
  G2 -->|pass| S[ResponseSanitizer]
  S --> O[Tool result: metadata stats URIs only]
  O --> L[Write app log: tool duration no attributes]
```

Pre-check examples: portal host allowlist, `max_rows_local`, writes disabled, export pixels cap.  
Post-check examples: row count in output, no raw `features[]`, redacted fields.

#### 3.4.3 Session bootstrap

```mermaid
sequenceDiagram
  participant Host as MCP host / agent
  participant MCP as Python MCP server
  participant G as Guardrails
  participant Ent as Enterprise 12.1 REST
  participant Br as ExB MCP Bridge

  Host->>MCP: session_connect_enterprise
  MCP->>G: verify portal host + auth mode
  MCP->>Ent: token / GIS connect
  Ent-->>MCP: OK
  MCP-->>Host: session_id + capability summary

  opt ExB app context
    Host->>MCP: session_attach_exb_app item_id
    MCP->>Ent: get ExB item config JSON
    MCP-->>Host: widgets maps actions summary only
  end

  opt Live map
    Host->>MCP: session_attach_bridge token widget_id
    Br->>MCP: WebSocket auth
    MCP-->>Br: session bound
    MCP-->>Host: bridge ready
  end
```

#### 3.4.4 Statistical analysis (no records to LLM)

```mermaid
flowchart TB
  Start[stats_aggregate / stats_test] --> Tier{Tier 1 possible?}
  Tier -->|yes| REST[groupBy + outStatistics on FeatureServer]
  REST --> Agg[Aggregated table in memory]
  Tier -->|no| Q[Bounded query or sample ≤ max_rows_local]
  Q --> DF[Local DataFrame]
  DF --> Ana[analysis_engine pandas/scipy]
  REST --> Ana
  Ana --> Cap{rows ≤ max_rows_in_tool_output?}
  Cap -->|no| Bin[Further aggregate / truncate with warning]
  Cap -->|yes| San[ResponseSanitizer]
  Bin --> San
  San --> Out[Summary table + test stats to LLM]
```

Feature geometry and attribute rows stay in the MCP process; the LLM sees only aggregates and test outputs.

#### 3.4.5 Simulation + map actions (live mode)

```mermaid
flowchart TB
  subgraph server [MCP server planning]
    S1[simulation_create] --> S2[Apply deltas in memory scenario]
    S2 --> S3[map_action_enqueue / push scenario]
    S3 --> Q[Session command queue]
  end

  subgraph bridge [ExB 1.22 execution]
    B1[Bridge poll or WebSocket push] --> B2{command type}
    B2 -->|filter select extent flash| B3[Map widget / data view API]
    B2 -->|scenario| B4[Client GraphicsLayer or renderer override]
    B3 --> Map[Web map display]
    B4 --> Map
  end

  Q --> B1
```

Nothing is written to Enterprise; scenario state lives in the MCP session until reset.

**Degraded mode (no bridge):** the queue is not consumed; tools return `action_plan` / `scenario` JSON for manual use or a later bridge attach.

#### 3.4.6 Animation playback

```mermaid
sequenceDiagram
  participant Host as Agent
  participant MCP as MCP server
  participant Br as MCP Bridge
  participant Map as Map widget

  Host->>MCP: animation_create_timeline
  loop Each step
    Host->>MCP: animation_add_keyframe extent + scenario_patch
    Note over MCP: keyframes hold aggregates/patches not feature lists
  end
  Host->>MCP: animation_start timeline_id fps
  MCP->>Br: timeline + scenario refs
  loop t = 0..N at fps
    Br->>Map: apply extent visibility scenario frame
    Map-->>Br: frame rendered
  end
  Br->>MCP: animation_complete optional
  MCP-->>Host: ack no raw data
```

#### 3.4.7 Infographic generation

```mermaid
flowchart LR
  I[infographic_render template + aggregate refs] --> V[viz_engine matplotlib/Pillow]
  V --> F[Temp file under session TTL]
  F --> R[Register MCP resource infographic://session/artifact]
  R --> H[Host/LLM sees caption + URI + dimensions]
  H --> U[User opens resource in client optional]
  L[session_reset] --> X[Delete temp files]
```

#### 3.4.8 Combined what-if workflow (typical agent path)

```mermaid
flowchart TD
  A[Connect Enterprise] --> B[Describe layer + web map]
  B --> C[stats_aggregate baseline]
  C --> D[simulation_create what-if deltas]
  D --> E[infographic_render comparison]
  E --> F[animation_from_time_field or manual keyframes]
  F --> G[animation_start via bridge]
  G --> H[map_action_enqueue highlight region]
  H --> I[Return: stats URI timeline_id no feature dump]
```

---

## 4. Data flow and privacy (requirement 4)

### 4.1 Principles

1. **Fetch locally:** Feature data is retrieved only inside the MCP server process.
2. **Return summaries only:** MCP tool results must pass through `ResponseSanitizer`.
3. **No bulk geometry/attributes in text:** Block lists of features, GeoJSON feature collections above thresholds, and raw HTML tables of records.
4. **Infographics/stat tables:** Aggregates only (e.g., ≤ `max_rows_in_tool_output` rows).
5. **MCP resources:** Binary assets (PNG/PDF) referenced by URI; LLM sees caption + metadata, not pixel decoding of sensitive data unless user opens resource.

### 4.2 Allowed in tool responses

- Counts, min/max/avg/stddev, histogram bin edges, correlation coefficients, p-values.
- Field names, layer ids, extents (bbox), spatial reference wkid.
- Web map/item ids, service URLs (if guardrails allow URL disclosure).
- Paths/`resource://` URIs to generated infographic files.
- **Simulation summaries:** e.g., “12 features would change status from A→B” without listing OIDs.
- **Action plans:** structured JSON for the bridge (extent, filter definition, renderer spec) without embedding full datasets.

### 4.3 Blocked or redacted

- `features[]` arrays, `returnIdsOnly` OID lists above threshold.
- Full `query` dumps, CSV exports, “sample 100 rows” in text unless user overrides guardrail (default off).
- Tokens, passwords, PII fields flagged in guardrails `redact_fields`.

### 4.4 Local analysis pipeline

See also **§3.4.2** (tool-call guardrails path) and **§3.4.4** (statistical analysis flow).

```
REST query (statistics / group by / geometry filter only)
    → optional bounded DataFrame in memory (max_rows_local)
    → analysis_engine
    → ResponseSanitizer
    → MCP tool result
```

When statistics are insufficient, **binning** via `groupByFieldsForStatistics` or server-side `quantization` is preferred over downloading raw features.

---

## 5. Enterprise integration (REST + ArcGIS API for Python)

### 5.1 Primary API surfaces

| Area | API | Use |
|------|-----|-----|
| Portal content | Sharing REST, `GIS.content` | Web maps, ExB apps, layers |
| Feature access | `FeatureLayer.query` | Stats, counts, selective geometry for local ops |
| Map services | MapServer REST | Layer info, dynamic layer JSON, export map (snapshot) |
| ExB items | Item `typeKeywords` / data | App config JSON |
| Utility | Geometry service, print task | Snapshots, layouts (if enabled) |

### 5.2 ExB “SDK” from Python (no Jimu in Python)

Python interacts with ExB by:

1. **Reading** Experience Builder application item JSON (`resources/config/config.json` pattern).
2. **Validating / proposing** changes to `messageActions`, data sources, widget layout (as **draft patches**, not saved by default).
3. **Emitting** bridge commands that mirror ExB triggers/actions documented for 1.22 (Extent changes, Filter, Flash, Select, Pan/Zoom, etc.).

No TypeScript execution in the MCP server.

---

## 6. Simulation on web map (requirement 5)

### 6.1 Concept: ephemeral scenario

A **scenario** = base web map context + in-memory delta:

- **Attribute overrides** keyed by `(layer_url, object_id)` — never written to Enterprise.
- **Ghost features** (new GeoJSON geometries) for “what-if” additions.
- **Removed/hidden** OIDs for “what-if” deletions.
- **Classification breaks** for choropleth preview.

### 6.2 Server tools

| Tool | Output |
|------|--------|
| `simulation_create` | `scenario_id` |
| `simulation_set_attribute` | summary counts |
| `simulation_add_features` | count + geometry type summary |
| `simulation_apply_renderer` | renderer spec for bridge |
| `simulation_clear` | ack |

### 6.3 Bridge behavior

Bridge widget pulls `scenario` via `bridge_poll` or push over WebSocket, applies:

- `GraphicsLayer` / `FeatureLayer` with **client-side** features, or
- **Unique value renderer** overrides on a copy of sublayer view,

and registers cleanup on scenario end.

**No persist:** disconnecting bridge or session TTL drops all scenarios.

---

## 7. Animation (requirement 6)

### 7.1 Timeline model

```json
{
  "timeline_id": "uuid",
  "fps": 2,
  "keyframes": [
    {
      "t": 0,
      "extent": {"xmin": 0, "ymin": 0, "xmax": 1, "ymax": 1, "wkid": 3857},
      "scenario_patch": { "attribute_updates": [] },
      "layer_visibility": {"layer_id": true}
    }
  ],
  "loop": false
}
```

### 7.2 Tools

| Tool | Role |
|------|------|
| `animation_create_timeline` | Create empty timeline |
| `animation_add_keyframe` | Append frame from scenario state or extent |
| `animation_from_time_field` | Build frames via REST `groupBy` on time buckets (counts/sums only in tool output) |
| `animation_export_plan` | Returns timeline JSON for bridge |
| `animation_start` / `animation_stop` | Bridge playback control |

Server does **not** stream feature records per frame—only **aggregates** or **precomputed classification** at each keyframe.

---

## 8. Map actions (requirement 9)

### 8.1 Action command schema (bridge)

Commands align with ExB 1.22 action concepts:

| `action_type` | Maps to ExB concept |
|---------------|---------------------|
| `extent` | Pan/Zoom / extent change |
| `filter` | Data filter on data view |
| `select` | Select data records |
| `flash` | Flash features |
| `clear_selection` | Clear selection |
| `show_popup` | Popup (OID + title only, content sanitized) |

Example:

```json
{
  "command_id": "uuid",
  "target": {"widget_id": "widget_12", "map_item_id": "abc123"},
  "action_type": "filter",
  "payload": {
    "where": "STATUS = 'Open'",
    "layer_id": "0"
  }
}
```

### 8.2 Tools

| Tool | Description |
|------|-------------|
| `map_action_enqueue` | Add command to session queue |
| `map_action_list_pending` | Metadata only (for debugging) |
| `map_action_clear` | Clear queue |
| `exb_action_plan_from_nl` | Optional: LLM-host side disabled; server maps structured args only |

**Server-only mode:** returns `action_plan.json` for manual use or future bridge connection.

---

## 9. Statistical analysis (requirement 8)

### 9.1 Tiers

| Tier | Method | Data volume |
|------|--------|-------------|
| 1 | REST `outStatistics`, `groupByFieldsForStatistics` | Server-side aggregation |
| 2 | Histogram via grouped queries | Bins only |
| 3 | Local tests on DataFrame | ≤ `max_rows_local` with random sampling if count exceeds cap |
| 4 | Spatial stats (Moran’s I, etc.) | Phase 2; requires `esda` or GeoAnalytics — behind guardrail |

### 9.2 Tools

| Tool | Returns |
|------|---------|
| `stats_describe_layer` | Field metadata from layer schema (REST) |
| `stats_aggregate` | Group-by table (sanitized) |
| `stats_correlation` | Correlation matrix for named numeric fields |
| `stats_test` | e.g., t-test, chi-square on aggregated tables |
| `stats_hotspot_proxy` | Z-scores by polygon via aggregate counts (not full Getis-Ord unless GA enabled) |

---

## 10. Infographics (requirement 7)

### 10.1 Outputs

- PNG (default), SVG, PDF (optional).
- Templates: **kpi_card**, **choropleth_legend**, **time_series**, **donut**, **comparison_table** (aggregates).

### 10.2 Tools

| Tool | Behavior |
|------|----------|
| `infographic_render` | Bind template + aggregate data → temp file |
| `infographic_map_snapshot` | MapServer `export` image if guardrails allow export |

### 10.3 MCP resources

Pattern: `infographic://{session_id}/{artifact_id}`  
Resources expire with session; file deleted on cleanup.

---

## 11. Guardrails configuration (requirement 11)

File: `config/guardrails.yaml` (path overridable via env `ARCGIS_MCP_GUARDRAILS`).

```yaml
version: 1

enterprise:
  allow_portal_writes: false          # edit items, publish, applyEdits
  allow_apply_edits: false
  allowed_portal_hosts:
    - "https://gis.example.com"
  max_request_timeout_sec: 60

data_privacy:
  max_rows_local: 5000                # max features in memory for analysis
  max_rows_in_tool_output: 100        # max rows in any tabular tool response
  max_features_in_bridge_command: 500 # max OIDs per select/flash
  allow_raw_geometry_in_output: false
  redact_fields: ["SSN", "EMAIL", "PHONE"]
  block_attributes_in_logs: true

map_export:
  allow_map_export: true
  max_export_pixels: 4096

simulation:
  max_scenarios_per_session: 10
  max_ghost_features_per_scenario: 1000

animation:
  max_keyframes: 120
  max_fps: 10

bridge:
  enabled: true
  require_token: true                 # shared secret for WebSocket
  bind_host: "127.0.0.1"
  bind_port: 8765

infographics:
  max_artifacts_per_session: 20
  max_file_mb: 10

logging:
  level: INFO
  log_file: "logs/arcgis-exb-mcp.log"
  rotate_mb: 50
  backup_count: 5
  log_rest_urls: false                # if true, still no tokens/attributes
```

**Enforcement points:** before REST query, after analysis, before bridge send, on resource registration.

Violations return structured MCP errors: `GUARDRAIL_VIOLATION` with reason code (no sensitive payload).

---

## 12. Logging (requirement 12)

| Sink | Content |
|------|---------|
| Rotating log file | Timestamp, level, session_id, tool name, duration, guardrail events, errors |
| MCP `logging` notification | WARNING+ to client (optional) |
| Never | Passwords, tokens, feature attributes (when `block_attributes_in_logs: true`) |

Log directory created at startup if missing. Session id correlated across bridge + tools.

---

## 13. MCP surface area (tools, resources, prompts)

### 13.1 Session lifecycle

| Tool | Purpose |
|------|---------|
| `session_connect_enterprise` | Validate auth; store `GIS` handle in session |
| `session_attach_exb_app` | Load ExB app item id; parse config summary (widget list, maps) |
| `session_attach_bridge` | Register bridge token + widget id |
| `session_status` | Connection, guardrails summary, pending actions count |
| `session_reset` | Clear scenarios, timelines, queues, temp artifacts |

### 13.2 Enterprise read tools

| Tool | Purpose |
|------|---------|
| `portal_search` | Search items (metadata only) |
| `layer_describe` | Schema, extent, capabilities |
| `layer_query_aggregate` | Wrapped stats query |
| `webmap_describe` | Operational layers summary |

### 13.3 ExB tools

| Tool | Purpose |
|------|---------|
| `exb_list_widgets` | From app config |
| `exb_list_message_actions` | Summarize configured actions |
| `exb_propose_action_patch` | Returns JSON Patch **for review** (not applied unless writes enabled) |

### 13.4 Prompts (optional)

| Prompt | Use |
|--------|-----|
| `analyze_map_workflow` | Guides agent through connect → describe → aggregate → infographic |
| `what_if_scenario` | Guides simulation + animation steps |

---

## 14. Proposed repository layout (post-approval)

```
c-mcp-exb/
  pyproject.toml
  README.md
  config/
    guardrails.yaml
    guardrails.example.yaml
  logs/                          # gitignored
  src/
    arcgis_exb_mcp/
      __main__.py                # entry: stdio MCP
      server.py
      guardrails/
      session/
      enterprise/
      exb/
      simulation/
      animation/
      map_actions/
      analysis/
      viz/
      bridge/
      sanitize/
      logging_config.py
  exb-bridge/                    # optional companion widget (ExB 1.22)
    manifest.json
    widgets/
      mcp-bridge/
        manifest.json
        src/...
  tests/
    unit/
    integration/                 # mock REST
  docs/
    DESIGN.md
```

---

## 15. Runtime and deployment

### 15.1 Cursor MCP config (illustrative)

```json
{
  "mcpServers": {
    "arcgis-exb": {
      "command": "uv",
      "args": ["run", "python", "-m", "arcgis_exb_mcp"],
      "env": {
        "ARCGIS_PORTAL_URL": "https://gis.example.com/portal",
        "ARCGIS_USERNAME": "${ARCGIS_USERNAME}",
        "ARCGIS_PASSWORD": "${ARCGIS_PASSWORD}",
        "ARCGIS_MCP_GUARDRAILS": "config/guardrails.yaml"
      }
    }
  }
}
```

### 15.2 Bridge connection

ExB app includes **MCP Bridge** widget configured with:

- WebSocket URL: `ws://127.0.0.1:8765` (or host machine from thin client)
- Shared secret matching session
- Target Map widget id

---

## 16. Security considerations

- TLS verification enforced for Enterprise URLs (`verify_ssl: true` default).
- Bridge token single-use or short TTL per session.
- **Default deny** portal writes and `applyEdits`.
- Rate limiting per session on REST queries (configurable).
- Temp files: restrictive permissions, delete on `session_reset` and process exit.

---

## 17. Testing strategy

| Layer | Approach |
|-------|----------|
| Unit | ResponseSanitizer, guardrails, scenario merge logic |
| REST | `responses` / `httpx` mock against captured Enterprise 12.1 fixtures |
| Integration | Dev portal + sample web map + ExB app with bridge |
| Privacy | Assert no tool output matches feature JSON patterns above thresholds |

---

## 18. Phased delivery

| Phase | Scope |
|-------|--------|
| **P0** | MCP skeleton, guardrails, logging, Enterprise connect, aggregate queries, sanitize |
| **P1** | Simulation + map action queue + bridge widget MVP |
| **P2** | Animation timelines, infographics templates |
| **P3** | Advanced spatial stats, print/snapshot, OAuth hardening |

---

## 19. Open questions for approval

1. **Bridge widget:** Required for your workflows, or is server-only action JSON sufficient initially?
2. **Portal writes:** Any need to save ExB config patches to portal, or strictly read-only forever?
3. **Map snapshots:** Use MapServer `export` (raster) vs Python-generated infographics only?
4. **Auth:** Username/password vs OAuth only for your Enterprise 12.1 deployment?
5. **GeoAnalytics / ImageServer:** In scope for v1 stats or explicitly out?
6. **MCP transport:** stdio-only, or also Streamable HTTP for shared team server?
7. **Package name / PyPI:** Internal wheel only or public open source?

---

## 20. Approval checklist

- [ ] Architecture (server + optional bridge) accepted  
- [ ] Privacy model (no feature records to LLM) accepted  
- [ ] Guardrails defaults accepted  
- [ ] Tool catalog scope for P0/P1 accepted  
- [ ] ExB bridge widget delivery accepted (if required for map simulate/animate)  
- [ ] Auth method confirmed  

**Sign-off:** _Name / date / notes_

---

*References: [ArcGIS Enterprise 12.1 REST scripting](https://doc.esri.com/en/arcgis-enterprise/12.1/administer/scripting-with-the-arcgis-rest-api.html), [ArcGIS API for Python](https://developers.arcgis.com/python/), [ExB message actions](https://developers.arcgis.com/experience-builder/guide/core-concepts/message-action/), [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).*