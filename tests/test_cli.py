from unittest.mock import patch

import pytest

from germany_jobs_mcp import __version__
from germany_jobs_mcp.__main__ import main


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == f"germany-jobs-mcp {__version__}"


def test_no_argument_starts_the_server():
    with patch("germany_jobs_mcp.__main__.build") as build:
        main([])
    build.return_value.run.assert_called_once_with("stdio")


def test_old_source_argument_explains_the_change(capsys):
    with pytest.raises(SystemExit) as e:
        main(["all"])
    assert e.value.code == 2
    assert "sources" in capsys.readouterr().err
