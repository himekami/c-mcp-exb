from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from arcgis_exb_mcp.animation.timeline import AnimationTimeline
from arcgis_exb_mcp.errors import SessionError
from arcgis_exb_mcp.map_actions.queue import MapActionCommand
from arcgis_exb_mcp.simulation.scenario import Scenario


@dataclass
class SessionState:
    session_id: str
    bridge_token: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    gis: Any | None = None
    portal_url: str | None = None
    exb_item_id: str | None = None
    exb_config_summary: dict[str, Any] = field(default_factory=dict)
    bridge_widget_id: str | None = None
    bridge_connected: bool = False
    scenarios: dict[str, Scenario] = field(default_factory=dict)
    timelines: dict[str, AnimationTimeline] = field(default_factory=dict)
    map_action_queue: list[MapActionCommand] = field(default_factory=list)
    infographics: dict[str, Path] = field(default_factory=dict)
    playback_timeline_id: str | None = None


class SessionStore:
    """In-memory session; no persistence."""

    def __init__(self) -> None:
        self._sessions: dict[str, SessionState] = {}
        self._active_id: str | None = None

    @property
    def active(self) -> SessionState:
        if not self._active_id or self._active_id not in self._sessions:
            raise SessionError("No active session. Call session_connect_enterprise first.")
        return self._sessions[self._active_id]

    def create(self) -> SessionState:
        sid = str(uuid.uuid4())
        state = SessionState(session_id=sid)
        self._sessions[sid] = state
        self._active_id = sid
        return state

    def get_or_create(self) -> SessionState:
        if self._active_id and self._active_id in self._sessions:
            return self._sessions[self._active_id]
        return self.create()

    def reset(self) -> None:
        state = self.active
        for path in state.infographics.values():
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        state.scenarios.clear()
        state.timelines.clear()
        state.map_action_queue.clear()
        state.infographics.clear()
        state.playback_timeline_id = None
        state.bridge_connected = False