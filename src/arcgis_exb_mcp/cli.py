from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Literal

from arcgis_exb_mcp import __version__
from arcgis_exb_mcp.app_context import AppContext
from arcgis_exb_mcp.server import create_mcp_server

Transport = Literal["stdio", "streamable-http"]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="arcgis-exb-mcp",
        description="MCP server for ArcGIS Enterprise 12.1 and Experience Builder 1.22",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    sub = parser.add_subparsers(dest="command", metavar="command")

    serve = sub.add_parser(
        "serve",
        help="Run the MCP server (default: Streamable HTTP on TCP)",
    )
    serve.add_argument(
        "-g",
        "--guardrails",
        type=Path,
        metavar="PATH",
        help="Path to guardrails YAML (or set ARCGIS_MCP_GUARDRAILS)",
    )
    serve.add_argument(
        "--transport",
        choices=("stdio", "streamable-http"),
        default=None,
        help="MCP transport (default from guardrails mcp_server.transport: streamable-http)",
    )
    serve.add_argument(
        "--host",
        metavar="HOST",
        default=None,
        help="TCP bind host for Streamable HTTP (default: 127.0.0.1)",
    )
    serve.add_argument(
        "--port",
        type=int,
        metavar="PORT",
        default=None,
        help="TCP port for Streamable HTTP (default: 8000)",
    )
    serve.add_argument(
        "--no-exb-bridge",
        action="store_true",
        help="Disable the Experience Builder MCP WebSocket bridge (exb-bridge)",
    )
    serve.add_argument(
        "--exb-bridge-host",
        metavar="HOST",
        help="Override bridge.bind_host from guardrails for the ExB MCP bridge",
    )
    serve.add_argument(
        "--exb-bridge-port",
        type=int,
        metavar="PORT",
        help="Override bridge.bind_port from guardrails for the ExB MCP bridge",
    )
    serve.add_argument(
        "--log-level",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Override logging.level from guardrails",
    )

    sub.add_parser("version", help="Print version and exit")
    return parser


def _mcp_http_url(host: str, port: int, path: str) -> str:
    display_host = host
    if ":" in host and not host.startswith("["):
        display_host = f"[{host}]"
    base_path = path if path.startswith("/") else f"/{path}"
    return f"http://{display_host}:{port}{base_path}"


async def _run_server(
    guardrails_path: Path | None,
    *,
    transport: str | None,
    host: str | None,
    port: int | None,
    bridge_enabled: bool | None,
    bridge_host: str | None,
    bridge_port: int | None,
    log_level: str | None,
) -> None:
    ctx = AppContext.create(
        guardrails_path=guardrails_path,
        bridge_enabled=bridge_enabled,
        bridge_host=bridge_host,
        bridge_port=bridge_port,
        log_level=log_level,
    )
    mcp_cfg = ctx.guardrails.mcp_server
    transport_raw = transport or mcp_cfg.transport
    if transport_raw not in ("stdio", "streamable-http"):
        raise ValueError(f"Invalid mcp_server.transport: {transport_raw}")
    mcp_transport: Transport = transport_raw  # type: ignore[assignment]
    bind_host = host or mcp_cfg.host
    bind_port = port or mcp_cfg.port
    ctx.logger.info("Starting arcgis-exb-mcp %s", __version__)
    if ctx.guardrails.bridge.enabled:
        await ctx.bridge.start()
    mcp = create_mcp_server(
        ctx,
        host=bind_host,
        port=bind_port,
        log_level=log_level,
    )
    try:
        if mcp_transport == "stdio":
            ctx.logger.info("MCP transport: stdio")
            await mcp.run_stdio_async()
        else:
            url = _mcp_http_url(bind_host, bind_port, mcp_cfg.streamable_http_path)
            ctx.logger.info("MCP transport: streamable-http on %s", url)
            await mcp.run_streamable_http_async()
    finally:
        await ctx.bridge.stop()


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    parser = _build_parser()

    if argv and argv[0] not in ("serve", "version", "-h", "--help", "--version"):
        if not argv[0].startswith("-"):
            argv = ["serve", *argv]
        else:
            argv = ["serve", *argv]
    elif not argv:
        argv = ["serve"]

    args = parser.parse_args(argv)

    if args.command == "version":
        print(f"arcgis-exb-mcp {__version__}")
        return 0

    if args.command == "serve":
        bridge_enabled: bool | None = False if args.no_exb_bridge else None
        try:
            asyncio.run(
                _run_server(
                    args.guardrails,
                    transport=args.transport,
                    host=args.host,
                    port=args.port,
                    bridge_enabled=bridge_enabled,
                    bridge_host=args.exb_bridge_host,
                    bridge_port=args.exb_bridge_port,
                    log_level=args.log_level,
                )
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())