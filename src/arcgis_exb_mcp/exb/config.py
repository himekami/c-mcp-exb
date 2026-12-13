from __future__ import annotations

import json
from typing import Any

from arcgis.gis import GIS

from arcgis_exb_mcp.errors import GuardrailViolation


def load_exb_app_summary(gis: GIS, item_id: str) -> dict[str, Any]:
    item = gis.content.get(item_id)
    if not item:
        raise GuardrailViolation("ITEM_NOT_FOUND", f"ExB item not found: {item_id}")

    config: dict[str, Any] = {}
    try:
        resources = item.resources.list()
        for res in resources:
            if "config/config.json" in res.get("resource", ""):
                raw = item.resources.get(res["resource"])
                config = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
                break
    except Exception:
        pass

    if not config:
        try:
            config = item.get_data() or {}
        except Exception:
            config = {}

    widgets = []
    for w in config.get("widgets") or config.get("widgetPool", {}).get("widgets") or []:
        widgets.append(
            {
                "id": w.get("id"),
                "label": w.get("label"),
                "name": w.get("name"),
                "uri": w.get("uri"),
            }
        )

    maps = [w for w in widgets if (w.get("name") or "").lower() == "map" or "map" in (w.get("uri") or "").lower()]

    message_actions = []
    for w in config.get("widgets") or []:
        for action in w.get("actions") or []:
            message_actions.append(
                {
                    "source_widget": w.get("id"),
                    "trigger": action.get("name") or action.get("type"),
                }
            )

    return {
        "item_id": item_id,
        "title": item.title,
        "widget_count": len(widgets),
        "widgets": widgets[:50],
        "map_widgets": maps,
        "message_action_count": len(message_actions),
        "message_actions_sample": message_actions[:20],
    }