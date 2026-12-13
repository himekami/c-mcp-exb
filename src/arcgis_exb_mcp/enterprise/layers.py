from __future__ import annotations

from typing import Any

from arcgis.features import FeatureLayer
from arcgis.gis import GIS

from arcgis_exb_mcp.errors import GuardrailViolation
from arcgis_exb_mcp.guardrails.loader import GuardrailsConfig
from arcgis_exb_mcp.sanitize.response import ResponseSanitizer


class LayerService:
    def __init__(self, gis: GIS, guardrails: GuardrailsConfig, sanitizer: ResponseSanitizer) -> None:
        self._gis = gis
        self._guardrails = guardrails
        self._sanitizer = sanitizer

    def resolve_layer(self, layer_url: str | None = None, item_id: str | None = None, layer_index: int = 0) -> FeatureLayer:
        if layer_url:
            return FeatureLayer(layer_url, gis=self._gis)
        if item_id:
            item = self._gis.content.get(item_id)
            if not item:
                raise GuardrailViolation("ITEM_NOT_FOUND", f"Item not found: {item_id}")
            layers = item.layers
            if not layers:
                raise GuardrailViolation("NO_LAYERS", f"Item has no layers: {item_id}")
            return layers[layer_index]
        raise GuardrailViolation("MISSING_LAYER_REF", "Provide layer_url or item_id.")

    def describe_layer(self, layer: FeatureLayer) -> dict[str, Any]:
        props = layer.properties
        fields = []
        for f in props.fields or []:
            fields.append(
                {
                    "name": f.get("name"),
                    "type": f.get("type"),
                    "alias": f.get("alias"),
                }
            )
        extent = props.extent if hasattr(props, "extent") else None
        return {
            "name": getattr(props, "name", None),
            "geometry_type": getattr(props, "geometryType", None),
            "fields": fields,
            "extent": extent,
            "capabilities": getattr(props, "capabilities", None),
        }

    def query_aggregate(
        self,
        layer: FeatureLayer,
        group_by_field: str,
        statistics: list[dict[str, str]],
        where: str = "1=1",
    ) -> list[dict[str, Any]]:
        result = layer.query(
            where=where,
            group_by_fields_for_statistics=group_by_field,
            out_statistics=statistics,
            as_df=True,
        )
        if result is None or (hasattr(result, "empty") and result.empty):
            return []
        rows = result.to_dict(orient="records")
        return self._sanitizer.sanitize_table(rows)

    def query_count(self, layer: FeatureLayer, where: str = "1=1") -> int:
        return int(layer.query(where=where, return_count_only=True))

    def local_dataframe(
        self,
        layer: FeatureLayer,
        where: str,
        out_fields: list[str],
    ) -> Any:
        import pandas as pd

        max_rows = self._guardrails.data_privacy.max_rows_local
        total = self.query_count(layer, where=where)
        if total > max_rows:
            raise GuardrailViolation(
                "LOCAL_ROW_CAP",
                f"Query matches {total} features; max_rows_local is {max_rows}. "
                "Use stats_aggregate with group-by instead.",
            )
        fs = layer.query(
            where=where,
            out_fields=",".join(out_fields),
            return_all_records=False,
            result_record_count=max_rows,
            as_df=True,
        )
        if fs is None or (isinstance(fs, pd.DataFrame) and fs.empty):
            return pd.DataFrame()
        return fs

    def webmap_summary(self, webmap_item_id: str) -> dict[str, Any]:
        item = self._gis.content.get(webmap_item_id)
        if not item:
            raise GuardrailViolation("ITEM_NOT_FOUND", f"Web map not found: {webmap_item_id}")
        data = item.get_data() or {}
        layers = []
        for op in data.get("operationalLayers") or []:
            layers.append(
                {
                    "id": op.get("id"),
                    "title": op.get("title"),
                    "url": op.get("url"),
                    "layerType": op.get("layerType"),
                }
            )
        return {
            "item_id": webmap_item_id,
            "title": item.title,
            "layer_count": len(layers),
            "operational_layers": layers,
        }