import pytest

from arcgis_exb_mcp.errors import GuardrailViolation
from arcgis_exb_mcp.guardrails.loader import DataPrivacyGuardrails
from arcgis_exb_mcp.sanitize.response import ResponseSanitizer


def test_sanitize_table_redacts_fields():
    san = ResponseSanitizer(
        DataPrivacyGuardrails(redact_fields=["EMAIL"], max_rows_in_tool_output=10)
    )
    rows = san.sanitize_table([{"name": "a", "EMAIL": "secret@example.com"}])
    assert rows[0]["EMAIL"] == "[REDACTED]"
    assert rows[0]["name"] == "a"


def test_blocks_features_key():
    san = ResponseSanitizer(DataPrivacyGuardrails())
    with pytest.raises(GuardrailViolation):
        san.sanitize({"features": [{"attributes": {}}]})