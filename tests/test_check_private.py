import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "check_private.py"
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(repo, *args):
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run(["git", *identity, *args], cwd=repo, env=ENV, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "scripts").mkdir()
    shutil.copy(SCRIPT, tmp_path / "scripts")
    (tmp_path / "_private_plans").mkdir()
    (tmp_path / "_private_plans" / "personal_strings.txt").write_text("zz-Secret\n\n")
    (tmp_path / "a.txt").write_text("clean\n")
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "a.txt")
    git(tmp_path, "commit", "-qm", "init")
    return tmp_path


def run(repo):
    cmd = [sys.executable, str(repo / "scripts" / "check_private.py")]
    return subprocess.run(cmd, cwd=repo, env=ENV, capture_output=True, text=True)


def test_clean_repo_passes(repo):
    assert run(repo).returncode == 0


def test_staged_hit_is_found_even_if_working_copy_is_clean(repo):
    (repo / "b.txt").write_text("x ZZ-SECRET y\n")
    git(repo, "add", "b.txt")
    (repo / "b.txt").write_text("clean\n")
    result = run(repo)
    assert (result.returncode, result.stdout.split()) == (1, ["b.txt"])


def test_unstaged_edit_of_tracked_file_is_found(repo):
    (repo / "a.txt").write_text("zz-secret\n")
    result = run(repo)
    assert (result.returncode, result.stdout.split()) == (1, ["a.txt"])


def test_untracked_file_is_ignored(repo):
    (repo / "notes.txt").write_text("zz-secret\n")
    assert run(repo).returncode == 0


def test_commit_message_hit_is_found(repo):
    git(repo, "commit", "-q", "--allow-empty", "-m", "about zz-secret")
    result = run(repo)
    assert result.returncode == 1
    assert "git log" in result.stdout


@pytest.mark.parametrize("where", ["branch", "tag", "stash"])
def test_hit_outside_head_is_found(repo, where):
    if where == "stash":
        (repo / "a.txt").write_text("changed\n")
        git(repo, "stash", "push", "-qm", "about zz-secret")
    else:
        git(repo, "checkout", "-q", "-b", "side")
        git(repo, "commit", "-q", "--allow-empty", "-m", "about zz-secret")
        if where == "tag":
            git(repo, "tag", "v0")
            git(repo, "checkout", "-q", "-")
            git(repo, "branch", "-q", "-D", "side")
        else:
            git(repo, "checkout", "-q", "-")
    result = run(repo)
    assert (result.returncode, result.stdout.split()) == (1, ["git", "log"])


def test_committer_identity_is_checked(repo):
    env = {
        **ENV,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "zz-secret@example.com",
    }
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "clean"], cwd=repo, env=env, check=True)
    result = run(repo)
    assert (result.returncode, result.stdout.split()) == (1, ["git", "log"])


def test_noreply_identity_is_not_a_hit(repo):
    env = {
        **ENV,
        "GIT_AUTHOR_NAME": "Sanan Akther",
        "GIT_AUTHOR_EMAIL": "58662059+sananakther6642@users.noreply.github.com",
        "GIT_COMMITTER_NAME": "Sanan Akther",
        "GIT_COMMITTER_EMAIL": "58662059+sananakther6642@users.noreply.github.com",
    }
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "clean"], cwd=repo, env=env, check=True)
    assert run(repo).returncode == 0


@pytest.mark.parametrize("content", [None, "", "\n  \n"])
def test_missing_or_empty_patterns_exit_2(repo, content):
    patterns = repo / "_private_plans" / "personal_strings.txt"
    patterns.unlink() if content is None else patterns.write_text(content)
    assert run(repo).returncode == 2
