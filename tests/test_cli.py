import pytest

from arcgis_exb_mcp.cli import main


def test_version_command():
    assert main(["version"]) == 0


def test_help_version_flag():
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0