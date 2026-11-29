import pytest

from germany_jobs_mcp.__main__ import main


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == "germany-jobs-mcp 0.1.0"
