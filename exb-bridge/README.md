# Experience Builder MCP Bridge (1.22)

Copy this folder into your **Experience Builder developer edition** `client/your-extensions` tree (or add `exb-bridge` to `tsconfig.json` `include`).

1. Build/run ExB dev server.
2. Add the **MCP Bridge** widget to your app.
3. In widget settings, set:
   - **websocketUrl**: from `session_connect_enterprise` (default `ws://127.0.0.1:8765`)
   - **sessionId** and **bridgeToken**: from `session_connect_enterprise`
   - **targetMapWidgetId**: Map widget id from `exb_list_widgets`
4. In Cursor, call `session_attach_bridge` with the same Map widget id.

The widget executes `extent`, `filter`, animation timelines, and receives scenario payloads pushed from the MCP server.