from __future__ import annotations

import os
from arcgis.gis import GIS

from arcgis_exb_mcp.errors import GuardrailViolation
from arcgis_exb_mcp.guardrails.loader import GuardrailsConfig


def connect_gis(guardrails: GuardrailsConfig, portal_url: str | None = None) -> tuple[GIS, str]:
    url = portal_url or os.environ.get("ARCGIS_PORTAL_URL")
    if not url:
        raise GuardrailViolation(
            "MISSING_PORTAL_URL",
            "Set ARCGIS_PORTAL_URL or pass portal_url.",
        )
    guardrails.assert_portal_host_allowed(url)

    token = os.environ.get("ARCGIS_TOKEN")
    username = os.environ.get("ARCGIS_USERNAME")
    password = os.environ.get("ARCGIS_PASSWORD")

    if token:
        gis = GIS(url, token=token)
    elif username and password:
        gis = GIS(url, username, password)
    else:
        raise GuardrailViolation(
            "MISSING_CREDENTIALS",
            "Set ARCGIS_TOKEN or ARCGIS_USERNAME and ARCGIS_PASSWORD.",
        )

    try:
        _ = gis.properties
    except Exception as exc:
        raise GuardrailViolation("AUTH_FAILED", "Could not authenticate to the portal.") from exc

    normalized = gis.url or url
    return gis, normalized.rstrip("/")