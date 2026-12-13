import pytest

from arcgis_exb_mcp.errors import GuardrailViolation
from arcgis_exb_mcp.guardrails.loader import EnterpriseGuardrails, GuardrailsConfig


def test_portal_host_allowlist():
    cfg = GuardrailsConfig(enterprise=EnterpriseGuardrails(allowed_portal_hosts=["https://gis.example.com"]))
    cfg.assert_portal_host_allowed("https://gis.example.com/portal")
    with pytest.raises(GuardrailViolation):
        cfg.assert_portal_host_allowed("https://evil.example.com")