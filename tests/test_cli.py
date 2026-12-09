import json
import tomllib
from pathlib import Path
from unittest.mock import patch

import pytest

from germany_jobs_mcp import __version__
from germany_jobs_mcp.__main__ import main


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == f"germany-jobs-mcp {__version__}"


def test_every_file_states_the_same_version():
    root = Path(__file__).parent.parent
    version = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    server = json.loads((root / "server.json").read_text())
    assert [__version__, server["version"], server["packages"][0]["version"]] == [version] * 3


def test_no_argument_starts_the_server():
    with patch("germany_jobs_mcp.__main__.build") as build:
        main([])
    build.return_value.run.assert_called_once_with("stdio")


def test_old_source_argument_explains_the_change(capsys):
    with pytest.raises(SystemExit) as e:
        main(["boards"])
    assert e.value.code == 2
    assert "sources" in capsys.readouterr().err


def test_all_still_starts_the_server_and_warns_on_stderr(capsys):
    with patch("germany_jobs_mcp.__main__.build") as build:
        main(["all"])
    build.return_value.run.assert_called_once_with("stdio")
    output = capsys.readouterr()
    assert "remove it" in output.err
    assert output.out == ""  # stdout carries the protocol
