import pytest

from germany_jobs_mcp import __version__
from germany_jobs_mcp.__main__ import main


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == f"germany-jobs-mcp {__version__}"
