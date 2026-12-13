from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from arcgis_exb_mcp.bridge.gateway import BridgeGateway
from arcgis_exb_mcp.guardrails.loader import GuardrailsConfig, load_guardrails
from arcgis_exb_mcp.logging_config import setup_logging
from arcgis_exb_mcp.sanitize.response import ResponseSanitizer
from arcgis_exb_mcp.session.store import SessionStore


@dataclass
class AppContext:
    guardrails: GuardrailsConfig
    sessions: SessionStore
    sanitizer: ResponseSanitizer
    bridge: BridgeGateway
    logger: logging.Logger
    temp_root: Path = field(default_factory=lambda: Path("temp") / "sessions")

    @classmethod
    def create(cls, guardrails_path: Path | None = None) -> AppContext:
        guardrails = load_guardrails(guardrails_path)
        logger = setup_logging(guardrails.logging)
        sessions = SessionStore()
        sanitizer = ResponseSanitizer(guardrails.data_privacy)
        bridge = BridgeGateway(guardrails.bridge, sessions)
        ctx = cls(
            guardrails=guardrails,
            sessions=sessions,
            sanitizer=sanitizer,
            bridge=bridge,
            logger=logger,
        )
        return ctx

    def session_temp_dir(self, session_id: str) -> Path:
        path = self.temp_root / session_id
        path.mkdir(parents=True, exist_ok=True)
        return path