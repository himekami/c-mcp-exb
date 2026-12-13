from __future__ import annotations

import asyncio
import json
from typing import Any

from mcp.server.fastmcp import FastMCP

from arcgis_exb_mcp.analysis import stats as stats_module
from arcgis_exb_mcp.animation.timeline import AnimationTimeline, Keyframe, new_timeline_id
from arcgis_exb_mcp.app_context import AppContext
from arcgis_exb_mcp.enterprise.client import connect_gis
from arcgis_exb_mcp.enterprise.layers import LayerService
from arcgis_exb_mcp.errors import GuardrailViolation, SessionError
from arcgis_exb_mcp.exb.config import load_exb_app_summary
from arcgis_exb_mcp.logging_config import SessionLogAdapter
from arcgis_exb_mcp.map_actions.queue import MapActionCommand, new_command_id
from arcgis_exb_mcp.simulation.scenario import AttributeOverride, Scenario, new_scenario_id
from arcgis_exb_mcp.viz.infographic import render_infographic


def create_mcp_server(
    ctx: AppContext,
    *,
    host: str | None = None,
    port: int | None = None,
    streamable_http_path: str | None = None,
    log_level: str | None = None,
) -> FastMCP:
    cfg = ctx.guardrails.mcp_server
    mcp = FastMCP(
        "arcgis-exb-mcp",
        json_response=True,
        host=host or cfg.host,
        port=port or cfg.port,
        streamable_http_path=streamable_http_path or cfg.streamable_http_path,
        log_level=(log_level or ctx.guardrails.logging.level).upper(),  # type: ignore[arg-type]
    )

    def _log() -> SessionLogAdapter:
        try:
            sid = ctx.sessions.active.session_id
        except SessionError:
            sid = "-"
        return SessionLogAdapter(ctx.logger, {"session_id": sid})

    def _ok(payload: Any) -> str:
        return json.dumps(ctx.sanitizer.sanitize(payload), indent=2)

    def _err(exc: Exception) -> str:
        if isinstance(exc, GuardrailViolation):
            return json.dumps(exc.to_dict(), indent=2)
        if isinstance(exc, SessionError):
            return json.dumps({"error": "SESSION_ERROR", "message": exc.message}, indent=2)
        ctx.logger.exception("tool_error")
        return json.dumps({"error": "INTERNAL", "message": str(exc)}, indent=2)

    def _layer_service() -> LayerService:
        state = ctx.sessions.active
        if not state.gis:
            raise SessionError("Not connected. Call session_connect_enterprise.")
        return LayerService(state.gis, ctx.guardrails, ctx.sanitizer)

    async def _notify_bridge() -> None:
        if ctx.guardrails.bridge.enabled:
            await ctx.bridge.broadcast_commands()

    @mcp.tool()
    def session_connect_enterprise(portal_url: str | None = None) -> str:
        """Authenticate to ArcGIS Enterprise 12.1 and start an ephemeral session."""
        try:
            state = ctx.sessions.create()
            gis, normalized = connect_gis(ctx.guardrails, portal_url)
            state.gis = gis
            state.portal_url = normalized
            _log().info("session_connect_enterprise ok")
            return _ok(
                {
                    "session_id": state.session_id,
                    "portal_url": normalized,
                    "bridge_token": state.bridge_token,
                    "bridge_ws": f"ws://{ctx.guardrails.bridge.bind_host}:{ctx.guardrails.bridge.bind_port}",
                }
            )
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def session_attach_exb_app(item_id: str) -> str:
        """Load Experience Builder app config summary (no full config dump)."""
        try:
            state = ctx.sessions.active
            summary = load_exb_app_summary(state.gis, item_id)
            state.exb_item_id = item_id
            state.exb_config_summary = summary
            _log().info("session_attach_exb_app %s", item_id)
            return _ok(summary)
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def session_attach_bridge(widget_id: str) -> str:
        """Register target Map widget id for bridge commands."""
        try:
            state = ctx.sessions.active
            state.bridge_widget_id = widget_id
            return _ok(
                {
                    "session_id": state.session_id,
                    "bridge_token": state.bridge_token,
                    "widget_id": widget_id,
                    "bridge_connected": state.bridge_connected,
                }
            )
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def session_status() -> str:
        """Session connection summary without sensitive data."""
        try:
            state = ctx.sessions.active
            return _ok(
                {
                    "session_id": state.session_id,
                    "portal_url": state.portal_url,
                    "exb_item_id": state.exb_item_id,
                    "bridge_connected": state.bridge_connected,
                    "scenarios": len(state.scenarios),
                    "timelines": len(state.timelines),
                    "pending_map_actions": sum(1 for c in state.map_action_queue if not c.delivered),
                    "infographics": len(state.infographics),
                    "playback_timeline_id": state.playback_timeline_id,
                }
            )
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def session_reset() -> str:
        """Clear scenarios, animations, queues, and temp infographics."""
        try:
            ctx.sessions.reset()
            _log().info("session_reset")
            return _ok({"status": "reset"})
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def portal_search(query: str, max_items: int = 10) -> str:
        """Search portal items; returns metadata only."""
        try:
            state = ctx.sessions.active
            max_items = min(max_items, ctx.guardrails.data_privacy.max_rows_in_tool_output)
            items = state.gis.content.search(query, max_items=max_items)
            rows = [
                {
                    "id": i.id,
                    "title": i.title,
                    "type": i.type,
                    "owner": i.owner,
                }
                for i in items
            ]
            return _ok({"count": len(rows), "items": rows})
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def layer_describe(layer_url: str | None = None, item_id: str | None = None, layer_index: int = 0) -> str:
        """Describe feature layer schema and extent."""
        try:
            svc = _layer_service()
            layer = svc.resolve_layer(layer_url, item_id, layer_index)
            return _ok(svc.describe_layer(layer))
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def layer_query_aggregate(
        group_by_field: str,
        statistic_field: str,
        statistic_type: str = "count",
        where: str = "1=1",
        layer_url: str | None = None,
        item_id: str | None = None,
        layer_index: int = 0,
    ) -> str:
        """Server-side group-by statistics (no raw features returned)."""
        try:
            svc = _layer_service()
            layer = svc.resolve_layer(layer_url, item_id, layer_index)
            stat_type = statistic_type.lower()
            on_field = statistic_field if stat_type != "count" else "1"
            stats_def = [
                {
                    "statisticType": stat_type,
                    "onStatisticField": on_field,
                    "outStatisticFieldName": f"{stat_type}_{statistic_field}",
                }
            ]
            rows = svc.query_aggregate(layer, group_by_field, stats_def, where=where)
            return _ok({"row_count": len(rows), "rows": rows})
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def webmap_describe(webmap_item_id: str) -> str:
        """Summarize operational layers in a web map item."""
        try:
            svc = _layer_service()
            return _ok(svc.webmap_summary(webmap_item_id))
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def exb_list_widgets() -> str:
        """List widgets from attached ExB app."""
        try:
            state = ctx.sessions.active
            if not state.exb_config_summary:
                raise SessionError("Attach an ExB app first with session_attach_exb_app.")
            return _ok(
                {
                    "widgets": state.exb_config_summary.get("widgets", []),
                    "map_widgets": state.exb_config_summary.get("map_widgets", []),
                }
            )
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def exb_list_message_actions() -> str:
        """Summarize configured message actions from attached ExB app."""
        try:
            state = ctx.sessions.active
            if not state.exb_config_summary:
                raise SessionError("Attach an ExB app first.")
            return _ok(
                {
                    "message_action_count": state.exb_config_summary.get("message_action_count", 0),
                    "message_actions_sample": state.exb_config_summary.get("message_actions_sample", []),
                }
            )
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def stats_describe_layer(
        layer_url: str | None = None,
        item_id: str | None = None,
        layer_index: int = 0,
    ) -> str:
        """Field metadata for statistical planning."""
        try:
            svc = _layer_service()
            layer = svc.resolve_layer(layer_url, item_id, layer_index)
            return _ok(svc.describe_layer(layer))
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def stats_aggregate(
        group_by_field: str,
        statistic_field: str,
        statistic_type: str = "count",
        where: str = "1=1",
        layer_url: str | None = None,
        item_id: str | None = None,
        layer_index: int = 0,
    ) -> str:
        """Alias for layer_query_aggregate."""
        return layer_query_aggregate(
            group_by_field,
            statistic_field,
            statistic_type,
            where,
            layer_url,
            item_id,
            layer_index,
        )

    @mcp.tool()
    def stats_correlation(
        fields: list[str],
        where: str = "1=1",
        layer_url: str | None = None,
        item_id: str | None = None,
        layer_index: int = 0,
    ) -> str:
        """Pearson correlation on a bounded local sample (never returned raw)."""
        try:
            svc = _layer_service()
            layer = svc.resolve_layer(layer_url, item_id, layer_index)
            df = svc.local_dataframe(layer, where, fields)
            result = stats_module.correlation_matrix(df, fields, ctx.sanitizer)
            return _ok(result)
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def stats_test(
        test: str,
        field_a: str,
        field_b: str | None = None,
        where: str = "1=1",
        layer_url: str | None = None,
        item_id: str | None = None,
        layer_index: int = 0,
    ) -> str:
        """Run describe, ttest_ind, or chi2 on bounded local data; returns test stats only."""
        try:
            svc = _layer_service()
            layer = svc.resolve_layer(layer_url, item_id, layer_index)
            fields = [field_a] + ([field_b] if field_b else [])
            df = svc.local_dataframe(layer, where, list(dict.fromkeys(fields)))
            result = stats_module.run_test(test, df, field_a, field_b, ctx.sanitizer)
            return _ok(result)
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def simulation_create(title: str, webmap_item_id: str | None = None) -> str:
        """Create an ephemeral what-if scenario."""
        try:
            state = ctx.sessions.active
            if len(state.scenarios) >= ctx.guardrails.simulation.max_scenarios_per_session:
                raise GuardrailViolation(
                    "SCENARIO_CAP",
                    "max_scenarios_per_session reached.",
                )
            sid = new_scenario_id()
            scenario = Scenario(scenario_id=sid, title=title, webmap_item_id=webmap_item_id)
            state.scenarios[sid] = scenario
            return _ok(scenario.summary())
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def simulation_set_attribute(
        scenario_id: str,
        layer_url: str,
        object_id: int,
        field: str,
        value: str,
    ) -> str:
        """Record an attribute override (not persisted to Enterprise)."""
        try:
            state = ctx.sessions.active
            scenario = state.scenarios.get(scenario_id)
            if not scenario:
                raise SessionError(f"Unknown scenario_id: {scenario_id}")
            scenario.attribute_overrides.append(
                AttributeOverride(layer_url, object_id, field, value)
            )
            return _ok(scenario.summary())
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    async def simulation_add_features(
        scenario_id: str,
        geojson_features: list[dict[str, Any]],
    ) -> str:
        """Add client-side ghost features for map preview (full geom sent to bridge only)."""
        try:
            state = ctx.sessions.active
            scenario = state.scenarios.get(scenario_id)
            if not scenario:
                raise SessionError(f"Unknown scenario_id: {scenario_id}")
            cap = ctx.guardrails.simulation.max_ghost_features_per_scenario
            if len(scenario.ghost_features) + len(geojson_features) > cap:
                raise GuardrailViolation("GHOST_FEATURE_CAP", f"Limit is {cap} ghost features.")
            scenario.ghost_features.extend(geojson_features)
            summary = scenario.summary()
            if state.bridge_connected:
                await ctx.bridge.push_scenario(scenario.to_bridge_payload())
            return _ok(summary)
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def simulation_apply_renderer(
        scenario_id: str,
        renderer_spec: dict[str, Any],
    ) -> str:
        """Attach a renderer spec for bridge choropleth preview."""
        try:
            state = ctx.sessions.active
            scenario = state.scenarios.get(scenario_id)
            if not scenario:
                raise SessionError(f"Unknown scenario_id: {scenario_id}")
            scenario.renderer_spec = renderer_spec
            return _ok(scenario.summary())
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def simulation_clear(scenario_id: str | None = None) -> str:
        """Remove one or all scenarios."""
        try:
            state = ctx.sessions.active
            if scenario_id:
                state.scenarios.pop(scenario_id, None)
            else:
                state.scenarios.clear()
            return _ok({"remaining": len(state.scenarios)})
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    async def map_action_enqueue(
        action_type: str,
        payload_json: str,
        widget_id: str | None = None,
        map_item_id: str | None = None,
    ) -> str:
        """Enqueue an Experience Builder map action for the bridge."""
        try:
            state = ctx.sessions.active
            payload = json.loads(payload_json) if payload_json else {}
            if action_type in ("select", "flash"):
                oids = payload.get("object_ids") or []
                if len(oids) > ctx.guardrails.data_privacy.max_features_in_bridge_command:
                    raise GuardrailViolation("BRIDGE_OID_CAP", "Too many object_ids.")
            target = {
                "widget_id": widget_id or state.bridge_widget_id or "",
                "map_item_id": map_item_id or "",
            }
            cmd = MapActionCommand(
                command_id=new_command_id(),
                action_type=action_type,  # type: ignore[arg-type]
                target=target,
                payload=payload,
            )
            state.map_action_queue.append(cmd)
            await _notify_bridge()
            return _ok({"command_id": cmd.command_id, "action_type": action_type})
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def map_action_list_pending() -> str:
        """List pending map commands (metadata only)."""
        try:
            state = ctx.sessions.active
            rows = [
                {
                    "command_id": c.command_id,
                    "action_type": c.action_type,
                    "delivered": c.delivered,
                    "target": c.target,
                }
                for c in state.map_action_queue
            ]
            return _ok({"commands": rows})
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def map_action_clear() -> str:
        """Clear the map action queue."""
        try:
            ctx.sessions.active.map_action_queue.clear()
            return _ok({"status": "cleared"})
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def animation_create_timeline(fps: int = 2, loop: bool = False) -> str:
        """Create an animation timeline."""
        try:
            state = ctx.sessions.active
            fps = min(fps, ctx.guardrails.animation.max_fps)
            tid = new_timeline_id()
            state.timelines[tid] = AnimationTimeline(timeline_id=tid, fps=fps, loop=loop)
            return _ok({"timeline_id": tid, "fps": fps, "loop": loop})
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def animation_add_keyframe(
        timeline_id: str,
        t: int,
        extent_json: str | None = None,
        scenario_id: str | None = None,
        scenario_patch_json: str | None = None,
        layer_visibility_json: str | None = None,
    ) -> str:
        """Append a keyframe to a timeline."""
        try:
            state = ctx.sessions.active
            tl = state.timelines.get(timeline_id)
            if not tl:
                raise SessionError(f"Unknown timeline_id: {timeline_id}")
            if len(tl.keyframes) >= ctx.guardrails.animation.max_keyframes:
                raise GuardrailViolation("KEYFRAME_CAP", "max_keyframes reached.")
            kf = Keyframe(
                t=t,
                extent=json.loads(extent_json) if extent_json else None,
                scenario_id=scenario_id,
                scenario_patch=json.loads(scenario_patch_json) if scenario_patch_json else {},
                layer_visibility=json.loads(layer_visibility_json) if layer_visibility_json else {},
            )
            tl.keyframes.append(kf)
            return _ok({"timeline_id": timeline_id, "keyframe_count": len(tl.keyframes)})
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def animation_from_time_field(
        timeline_id: str,
        group_by_field: str,
        layer_url: str | None = None,
        item_id: str | None = None,
        layer_index: int = 0,
        where: str = "1=1",
    ) -> str:
        """Build keyframes from time buckets using count aggregates only."""
        try:
            state = ctx.sessions.active
            tl = state.timelines.get(timeline_id)
            if not tl:
                raise SessionError(f"Unknown timeline_id: {timeline_id}")
            svc = _layer_service()
            layer = svc.resolve_layer(layer_url, item_id, layer_index)
            rows = svc.query_aggregate(
                layer,
                group_by_field,
                [
                    {
                        "statisticType": "count",
                        "onStatisticField": "1",
                        "outStatisticFieldName": "feature_count",
                    }
                ],
                where=where,
            )
            tl.keyframes.clear()
            for i, row in enumerate(rows):
                tl.keyframes.append(
                    Keyframe(
                        t=i,
                        scenario_patch={
                            "bucket": row.get(group_by_field),
                            "feature_count": row.get("feature_count"),
                        },
                    )
                )
            return _ok(
                {
                    "timeline_id": timeline_id,
                    "keyframe_count": len(tl.keyframes),
                    "bucket_summary": rows,
                }
            )
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def animation_export_plan(timeline_id: str) -> str:
        """Export timeline JSON for bridge playback."""
        try:
            tl = ctx.sessions.active.timelines.get(timeline_id)
            if not tl:
                raise SessionError(f"Unknown timeline_id: {timeline_id}")
            return _ok(tl.to_dict())
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    async def animation_start(timeline_id: str) -> str:
        """Signal bridge to start timeline playback."""
        try:
            state = ctx.sessions.active
            tl = state.timelines.get(timeline_id)
            if not tl:
                raise SessionError(f"Unknown timeline_id: {timeline_id}")
            state.playback_timeline_id = timeline_id
            cmd = MapActionCommand(
                command_id=new_command_id(),
                action_type="animation_start",
                target={"widget_id": state.bridge_widget_id or "", "map_item_id": ""},
                payload=tl.to_dict(),
            )
            state.map_action_queue.append(cmd)
            await ctx.bridge.push_timeline(tl.to_dict())
            await _notify_bridge()
            return _ok({"timeline_id": timeline_id, "status": "started"})
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    async def animation_stop() -> str:
        """Signal bridge to stop playback."""
        try:
            state = ctx.sessions.active
            state.playback_timeline_id = None
            cmd = MapActionCommand(
                command_id=new_command_id(),
                action_type="animation_stop",
                target={"widget_id": state.bridge_widget_id or "", "map_item_id": ""},
                payload={},
            )
            state.map_action_queue.append(cmd)
            await _notify_bridge()
            return _ok({"status": "stopped"})
        except Exception as exc:
            return _err(exc)

    @mcp.tool()
    def infographic_render(
        template: str,
        title: str,
        label_field: str,
        value_field: str,
        data_rows_json: str,
    ) -> str:
        """Render aggregate infographic to a temp PNG; returns resource URI."""
        try:
            state = ctx.sessions.active
            if len(state.infographics) >= ctx.guardrails.infographics.max_artifacts_per_session:
                raise GuardrailViolation("INFOGRAPHIC_CAP", "max_artifacts_per_session reached.")
            rows = json.loads(data_rows_json)
            if not isinstance(rows, list):
                raise GuardrailViolation("INVALID_DATA", "data_rows_json must be a JSON array.")
            rows = ctx.sanitizer.sanitize_table(rows)
            temp_dir = ctx.session_temp_dir(state.session_id)
            artifact_id, path = render_infographic(
                template,
                title,
                rows,
                label_field,
                value_field,
                temp_dir,
                ctx.guardrails.infographics.max_file_mb,
            )
            uri = f"infographic://{state.session_id}/{artifact_id}"
            state.infographics[uri] = path
            return _ok(
                {
                    "resource_uri": uri,
                    "title": title,
                    "template": template,
                    "path": str(path),
                }
            )
        except Exception as exc:
            return _err(exc)

    @mcp.resource("infographic://{session_id}/{artifact_id}")
    def read_infographic(session_id: str, artifact_id: str) -> bytes:
        """Read generated infographic bytes for MCP clients."""
        uri = f"infographic://{session_id}/{artifact_id}"
        state = ctx.sessions.active
        if state.session_id != session_id:
            raise ValueError("Session mismatch for infographic resource.")
        path = state.infographics.get(uri)
        if not path or not path.is_file():
            raise FileNotFoundError(uri)
        return path.read_bytes()

    return mcp