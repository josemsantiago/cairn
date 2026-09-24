from cairn.discover import Environment, StubCloud, discover, discover_repos


def test_discover_repos_finds_a_git_dir(tmp_path):
    (tmp_path / "proj" / ".git").mkdir(parents=True)
    (tmp_path / "notrepo").mkdir()
    repos = discover_repos(tmp_path)
    names = {r.name for r in repos}
    assert names == {"proj"}


def test_discover_assembles_the_environment(tmp_path):
    (tmp_path / "svc" / ".git").mkdir(parents=True)
    env = discover(
        tmp_path,
        agents_dir=str(tmp_path / "no-agents"),  # empty -> bench comes from overrides
        overrides={"sre-verifier": {"served": ["sre/verify"], "cost_class": "mid"}},
        cloud=StubCloud({"account": "123456789012", "regions": ["us-east-1"]}),
        tools=["mcp:github", "mcp:jira"],
    )
    assert isinstance(env, Environment)
    assert {r.name for r in env.repos} == {"svc"}
    assert "sre-verifier" in env.bench
    assert env.cloud["account"] == "123456789012"
    assert env.tools == ["mcp:github", "mcp:jira"]


def test_discover_repos_handles_missing_root(tmp_path):
    assert discover_repos(tmp_path / "nope") == []


def test_redact_remote_strips_embedded_credentials():
    from cairn.discover.environment import _redact_remote
    assert _redact_remote(
        "https://x-access-token:SECRET@github.com/o/r.git") == "https://github.com/o/r.git"
    assert _redact_remote("git@github.com:o/r.git") == "git@github.com:o/r.git"
    assert _redact_remote(None) is None
