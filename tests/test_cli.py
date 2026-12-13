import pytest

from arcgis_exb_mcp.cli import _build_parser, _mcp_http_url, main


def test_version_command():
    assert main(["version"]) == 0


def test_help_version_flag():
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0


def test_serve_parser_defaults():
    args = _build_parser().parse_args(["serve"])
    assert args.transport is None
    assert args.host is None
    assert args.port is None


def test_mcp_http_url():
    assert _mcp_http_url("127.0.0.1", 8000, "/mcp") == "http://127.0.0.1:8000/mcp"