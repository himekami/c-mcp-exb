from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AttributeOverride:
    layer_url: str
    object_id: int
    field: str
    value: Any


@dataclass
class Scenario:
    scenario_id: str
    title: str
    webmap_item_id: str | None = None
    attribute_overrides: list[AttributeOverride] = field(default_factory=list)
    ghost_features: list[dict[str, Any]] = field(default_factory=list)
    hidden_object_ids: dict[str, list[int]] = field(default_factory=dict)
    renderer_spec: dict[str, Any] | None = None

    def summary(self) -> dict[str, Any]:
        geom_types: dict[str, int] = {}
        for gf in self.ghost_features:
            g = gf.get("geometry") or {}
            t = g.get("type", "unknown")
            geom_types[t] = geom_types.get(t, 0) + 1
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "attribute_override_count": len(self.attribute_overrides),
            "ghost_feature_count": len(self.ghost_features),
            "ghost_geometry_types": geom_types,
            "hidden_layer_count": len(self.hidden_object_ids),
            "has_renderer": self.renderer_spec is not None,
        }

    def to_bridge_payload(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "title": self.title,
            "attribute_overrides": [
                {
                    "layer_url": o.layer_url,
                    "object_id": o.object_id,
                    "field": o.field,
                    "value": o.value,
                }
                for o in self.attribute_overrides
            ],
            "ghost_feature_count": len(self.ghost_features),
            "ghost_features": self.ghost_features,
            "hidden_object_ids": self.hidden_object_ids,
            "renderer_spec": self.renderer_spec,
        }


def new_scenario_id() -> str:
    return str(uuid.uuid4())