"""Allow `python -m arcgis_exb_mcp` as an alias for the CLI."""

from arcgis_exb_mcp.cli import main

if __name__ == "__main__":
    raise SystemExit(main())