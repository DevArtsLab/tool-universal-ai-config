"""Tests for hierarchical workspace/project configuration."""

import json

from universal_ai_config.config import UnifiedConfig
from universal_ai_config.environment import AgentEnv


def _write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


def _env(tmp_path):
    return AgentEnv(base=tmp_path / "home" / ".agents")


def test_project_config_chain_orders_nearest_before_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    repo = workspace / "repo"
    nested = repo / "src" / "pkg"
    nested.mkdir(parents=True)
    (workspace / ".agents").mkdir()
    (repo / ".agents").mkdir()

    chain = _env(tmp_path).project_config_chain(cwd=nested)

    assert chain == [repo / ".agents", workspace / ".agents"]


def test_project_config_chain_crosses_git_repo_boundary(tmp_path):
    workspace = tmp_path / "workspace"
    repo = workspace / "repo"
    repo.mkdir(parents=True)
    (workspace / ".agents").mkdir()
    (repo / ".git").mkdir()

    chain = _env(tmp_path).project_config_chain(cwd=repo)

    assert chain == [workspace / ".agents"]


def test_config_precedence_orders_leaf_local_before_workspace_and_user(tmp_path):
    workspace = tmp_path / "workspace"
    repo = workspace / "repo"
    repo.mkdir(parents=True)
    env = _env(tmp_path)

    for directory in (workspace / ".agents", repo / ".agents", env.config):
        directory.mkdir(parents=True, exist_ok=True)
        _write_json(directory / "config.json", {})
    _write_json(workspace / ".agents" / "config.local.json", {})
    _write_json(repo / ".agents" / "config.local.json", {})

    assert env.get_config_precedence(cwd=repo) == [
        repo / ".agents" / "config.local.json",
        repo / ".agents" / "config.json",
        workspace / ".agents" / "config.local.json",
        workspace / ".agents" / "config.json",
        env.config / "config.json",
    ]


def test_merged_config_inherits_workspace_and_adds_permissions(tmp_path):
    workspace = tmp_path / "workspace"
    repo = workspace / "repo"
    repo.mkdir(parents=True)
    (repo / ".git").mkdir()
    env = _env(tmp_path)

    _write_json(
        env.config / "config.json",
        {
            "permissions": {"ask": ["Exec(sudo *)"]},
            "read_config_from": {"claude": True, "windsurf": True},
        },
    )
    _write_json(
        workspace / ".agents" / "config.json",
        {
            "permissions": {"ask": ["Exec(git push *)"]},
            "read_config_from": {"claude": False},
            "providers": {"devin": {"permissions": {"ask": ["Exec(labctl *)"]}}},
        },
    )
    _write_json(
        repo / ".agents" / "config.json",
        {
            "permissions": {"allow": [], "deny": [], "ask": []},
            "providers": {"devin": {"permissions": {"ask": ["Exec(make release)"]}}},
        },
    )
    _write_json(repo / ".agents" / "config.local.json", {"read_config_from": {"windsurf": False}})

    merged = UnifiedConfig(env=env).get_merged_config(cwd=repo)

    assert merged["permissions"]["ask"] == ["Exec(sudo *)", "Exec(git push *)"]
    assert merged["providers"]["devin"]["permissions"]["ask"] == [
        "Exec(labctl *)",
        "Exec(make release)",
    ]
    assert merged["read_config_from"]["claude"] is False
    assert merged["read_config_from"]["windsurf"] is False


def test_merged_config_layers_mcp_configs_across_workspace_hierarchy(tmp_path):
    workspace = tmp_path / "workspace"
    repo = workspace / "repo"
    repo.mkdir(parents=True)
    env = _env(tmp_path)

    _write_json(env.config / "config.json", {})
    _write_json(workspace / ".agents" / "config.json", {})
    _write_json(repo / ".agents" / "config.json", {})
    _write_json(
        workspace / ".agents" / "mcp-config.json",
        {
            "context_servers": {
                "workspace-server": {"command": "workspace"},
                "overridden-server": {"command": "workspace"},
            }
        },
    )
    _write_json(
        repo / ".agents" / "mcp-config.json",
        {
            "context_servers": {
                "repo-server": {"command": "repo"},
                "overridden-server": {"command": "repo"},
            }
        },
    )
    _write_json(
        repo / ".agents" / "mcp-config.local.json",
        {"context_servers": {"overridden-server": {"command": "local"}}},
    )

    merged = UnifiedConfig(env=env).get_merged_config(cwd=repo)

    assert merged["context_servers"]["workspace-server"]["command"] == "workspace"
    assert merged["context_servers"]["repo-server"]["command"] == "repo"
    assert merged["context_servers"]["overridden-server"]["command"] == "local"
