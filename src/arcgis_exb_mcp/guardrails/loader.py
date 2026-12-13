from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml
from pydantic import BaseModel, Field

from arcgis_exb_mcp.errors import GuardrailViolation


class EnterpriseGuardrails(BaseModel):
    allow_portal_writes: bool = False
    allow_apply_edits: bool = False
    allowed_portal_hosts: list[str] = Field(default_factory=list)
    max_request_timeout_sec: int = 60


class DataPrivacyGuardrails(BaseModel):
    max_rows_local: int = 5000
    max_rows_in_tool_output: int = 100
    max_features_in_bridge_command: int = 500
    allow_raw_geometry_in_output: bool = False
    redact_fields: list[str] = Field(default_factory=list)
    block_attributes_in_logs: bool = True


class MapExportGuardrails(BaseModel):
    allow_map_export: bool = True
    max_export_pixels: int = 4096


class SimulationGuardrails(BaseModel):
    max_scenarios_per_session: int = 10
    max_ghost_features_per_scenario: int = 1000


class AnimationGuardrails(BaseModel):
    max_keyframes: int = 120
    max_fps: int = 10


class McpServerGuardrails(BaseModel):
    transport: str = "streamable-http"
    host: str = "127.0.0.1"
    port: int = 8000
    streamable_http_path: str = "/mcp"


class BridgeGuardrails(BaseModel):
    enabled: bool = True
    require_token: bool = True
    bind_host: str = "127.0.0.1"
    bind_port: int = 8765


class InfographicsGuardrails(BaseModel):
    max_artifacts_per_session: int = 20
    max_file_mb: int = 10


class LoggingGuardrails(BaseModel):
    level: str = "INFO"
    log_file: str = "logs/arcgis-exb-mcp.log"
    rotate_mb: int = 50
    backup_count: int = 5
    log_rest_urls: bool = False


class GuardrailsConfig(BaseModel):
    version: int = 1
    enterprise: EnterpriseGuardrails = Field(default_factory=EnterpriseGuardrails)
    data_privacy: DataPrivacyGuardrails = Field(default_factory=DataPrivacyGuardrails)
    map_export: MapExportGuardrails = Field(default_factory=MapExportGuardrails)
    simulation: SimulationGuardrails = Field(default_factory=SimulationGuardrails)
    animation: AnimationGuardrails = Field(default_factory=AnimationGuardrails)
    mcp_server: McpServerGuardrails = Field(default_factory=McpServerGuardrails)
    bridge: BridgeGuardrails = Field(default_factory=BridgeGuardrails)
    infographics: InfographicsGuardrails = Field(default_factory=InfographicsGuardrails)
    logging: LoggingGuardrails = Field(default_factory=LoggingGuardrails)

    def assert_portal_host_allowed(self, portal_url: str) -> None:
        allowed = self.enterprise.allowed_portal_hosts
        if not allowed:
            return
        parsed = urlparse(portal_url.rstrip("/"))
        host_base = f"{parsed.scheme}://{parsed.netloc}".lower()
        normalized = {h.rstrip("/").lower() for h in allowed}
        if host_base not in normalized:
            raise GuardrailViolation(
                "PORTAL_HOST_DENIED",
                f"Portal host not in allowed_portal_hosts: {host_base}",
            )

    def assert_portal_writes(self) -> None:
        if not self.enterprise.allow_portal_writes:
            raise GuardrailViolation("PORTAL_WRITES_DISABLED", "Portal writes are disabled.")

    def assert_apply_edits(self) -> None:
        if not self.enterprise.allow_apply_edits:
            raise GuardrailViolation("APPLY_EDITS_DISABLED", "applyEdits is disabled.")


def _default_guardrails_path() -> Path:
    env = os.environ.get("ARCGIS_MCP_GUARDRAILS")
    if env:
        return Path(env)
    root = Path(__file__).resolve().parents[3]
    candidate = root / "config" / "guardrails.yaml"
    if candidate.is_file():
        return candidate
    return root / "config" / "guardrails.example.yaml"


def load_guardrails(path: Path | None = None) -> GuardrailsConfig:
    cfg_path = path or _default_guardrails_path()
    raw: dict[str, Any] = {}
    if cfg_path.is_file():
        with cfg_path.open(encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    return GuardrailsConfig.model_validate(raw)