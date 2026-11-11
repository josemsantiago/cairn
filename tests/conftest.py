import subprocess

import pytest


@pytest.fixture(autouse=True)
def private_state(tmp_path, monkeypatch):
    """Every test keeps Cairn's state in its own temp folder, never in ~/.local/state."""
    monkeypatch.setenv("CAIRN_STATE_DIR", str(tmp_path / "cairn-state"))


def make_repo(path, origin=None):
    """A git repository with one commit, and optionally an origin to push to."""
    run = lambda *a, cwd=path: subprocess.run(a, cwd=cwd, check=True, capture_output=True)
    path.mkdir(parents=True, exist_ok=True)
    run("git", "init", "-q", "-b", "main")
    for k, v in (("user.email", "dev@example.com"), ("user.name", "Dev")):
        run("git", "config", k, v)
    (path / "app.py").write_text("x = 1\n")
    run("git", "add", "-A")
    run("git", "commit", "-qm", "init")
    if origin is not None:
        run("git", "init", "-q", "--bare", str(origin), cwd=path.parent)
        run("git", "remote", "add", "origin", str(origin))
    return path


@pytest.fixture
def repo(tmp_path):
    return make_repo(tmp_path / "repo")
