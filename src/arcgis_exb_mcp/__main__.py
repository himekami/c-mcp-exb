from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from arcgis_exb_mcp.app_context import AppContext
from arcgis_exb_mcp.server import create_mcp_server


def _ensure_src_path() -> None:
    root = Path(__file__).resolve().parents[2]
    src = root / "src"
    if src.is_dir() and str(src) not in sys.path:
        sys.path.insert(0, str(src))


async def _run_async() -> None:
    ctx = AppContext.create()
    ctx.logger.info("Starting arcgis-exb-mcp")
    if ctx.guardrails.bridge.enabled:
        await ctx.bridge.start()
    mcp = create_mcp_server(ctx)
    try:
        await mcp.run_stdio_async()
    finally:
        await ctx.bridge.stop()


def main() -> None:
    _ensure_src_path()
    asyncio.run(_run_async())


if __name__ == "__main__":
    main()