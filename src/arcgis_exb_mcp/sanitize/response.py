from __future__ import annotations

import json
import re
from typing import Any

from arcgis_exb_mcp.errors import GuardrailViolation
from arcgis_exb_mcp.guardrails.loader import DataPrivacyGuardrails


class ResponseSanitizer:
    """Strip or block sensitive bulk data from tool outputs."""

    _FEATURE_KEYS = frozenset({"features", "FeatureSet", "featureSet"})

    def __init__(self, privacy: DataPrivacyGuardrails) -> None:
        self._privacy = privacy

    def sanitize(self, payload: Any) -> Any:
        cleaned = self._walk(payload)
        self._assert_no_feature_blobs(cleaned)
        return cleaned

    def sanitize_table(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        max_rows = self._privacy.max_rows_in_tool_output
        if len(rows) > max_rows:
            raise GuardrailViolation(
                "OUTPUT_ROW_CAP",
                f"Table has {len(rows)} rows; max_rows_in_tool_output is {max_rows}.",
            )
        redact = {f.upper() for f in self._privacy.redact_fields}
        out: list[dict[str, Any]] = []
        for row in rows:
            out.append(
                {
                    k: ("[REDACTED]" if k.upper() in redact else v)
                    for k, v in row.items()
                }
            )
        return out

    def _walk(self, obj: Any) -> Any:
        redact = {f.upper() for f in self._privacy.redact_fields}
        if isinstance(obj, dict):
            new: dict[str, Any] = {}
            for k, v in obj.items():
                if k in self._FEATURE_KEYS:
                    raise GuardrailViolation(
                        "FEATURES_IN_OUTPUT",
                        "Raw feature collections are not allowed in tool output.",
                    )
                if k.upper() in redact:
                    new[k] = "[REDACTED]"
                else:
                    new[k] = self._walk(v)
            return new
        if isinstance(obj, list):
            if len(obj) > self._privacy.max_rows_in_tool_output and self._looks_like_records(obj):
                raise GuardrailViolation(
                    "OUTPUT_ROW_CAP",
                    f"List length {len(obj)} exceeds max_rows_in_tool_output.",
                )
            return [self._walk(x) for x in obj]
        if isinstance(obj, str) and not self._privacy.allow_raw_geometry_in_output:
            if self._looks_like_geojson(obj):
                raise GuardrailViolation(
                    "GEOMETRY_IN_OUTPUT",
                    "Raw GeoJSON strings are not allowed in tool output.",
                )
        return obj

    @staticmethod
    def _looks_like_records(obj: list[Any]) -> bool:
        if not obj:
            return False
        sample = obj[0]
        return isinstance(sample, dict) and (
            "attributes" in sample or len(sample) > 3
        )

    @staticmethod
    def _looks_like_geojson(s: str) -> bool:
        t = s.strip()
        if not t.startswith("{"):
            return False
        try:
            parsed = json.loads(t)
        except json.JSONDecodeError:
            return False
        return isinstance(parsed, dict) and parsed.get("type") in (
            "Feature",
            "FeatureCollection",
            "Polygon",
            "MultiPolygon",
        )

    def _assert_no_feature_blobs(self, obj: Any) -> None:
        text = json.dumps(obj, default=str)
        if re.search(r'"features"\s*:\s*\[', text):
            raise GuardrailViolation(
                "FEATURES_IN_OUTPUT",
                "Serialized output contains a features array.",
            )