from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING

import websockets
from websockets.server import WebSocketServerProtocol

from arcgis_exb_mcp.guardrails.loader import BridgeGuardrails

if TYPE_CHECKING:
    from arcgis_exb_mcp.session.store import SessionStore

logger = logging.getLogger("arcgis_exb_mcp.bridge")


class BridgeGateway:
    """WebSocket channel for ExB MCP Bridge widget."""

    def __init__(self, cfg: BridgeGuardrails, sessions: SessionStore) -> None:
        self._cfg = cfg
        self._sessions = sessions
        self._clients: set[WebSocketServerProtocol] = set()
        self._server: websockets.server.Serve | None = None

    async def start(self) -> None:
        if not self._cfg.enabled:
            return
        self._server = await websockets.serve(
            self._handler,
            self._cfg.bind_host,
            self._cfg.bind_port,
        )
        logger.info(
            "Bridge gateway listening on ws://%s:%s",
            self._cfg.bind_host,
            self._cfg.bind_port,
        )

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()
        for ws in list(self._clients):
            await ws.close()
        self._clients.clear()

    async def broadcast_commands(self) -> None:
        if not self._clients:
            return
        try:
            state = self._sessions.active
        except Exception:
            return
        pending = [c.to_dict() for c in state.map_action_queue if not c.delivered]
        if not pending:
            return
        message = json.dumps({"type": "commands", "commands": pending})
        dead: list[WebSocketServerProtocol] = []
        for ws in self._clients:
            try:
                await ws.send(message)
                for c in state.map_action_queue:
                    if not c.delivered:
                        c.delivered = True
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)

    async def push_timeline(self, timeline: dict) -> None:
        message = json.dumps({"type": "animation", "timeline": timeline})
        await self._send_all(message)

    async def push_scenario(self, scenario_payload: dict) -> None:
        message = json.dumps({"type": "scenario", "scenario": scenario_payload})
        await self._send_all(message)

    async def _send_all(self, message: str) -> None:
        dead: list[WebSocketServerProtocol] = []
        for ws in self._clients:
            try:
                await ws.send(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)

    async def _handler(self, websocket: WebSocketServerProtocol) -> None:
        try:
            auth_msg = await asyncio.wait_for(websocket.recv(), timeout=30)
            auth = json.loads(auth_msg)
            token = auth.get("token")
            session_id = auth.get("session_id")

            if self._cfg.require_token:
                state = self._sessions.active
                if token != state.bridge_token:
                    await websocket.send(json.dumps({"type": "error", "message": "invalid token"}))
                    return
                if session_id and session_id != state.session_id:
                    await websocket.send(json.dumps({"type": "error", "message": "session mismatch"}))
                    return
                state.bridge_connected = True
                state.bridge_widget_id = auth.get("widget_id")

            self._clients.add(websocket)
            await websocket.send(
                json.dumps({"type": "ready", "session_id": self._sessions.active.session_id})
            )

            async for raw in websocket:
                msg = json.loads(raw)
                if msg.get("type") == "ping":
                    await websocket.send(json.dumps({"type": "pong"}))
                elif msg.get("type") == "poll":
                    await self.broadcast_commands()
        except Exception as exc:
            logger.warning("Bridge client disconnected: %s", exc)
        finally:
            self._clients.discard(websocket)