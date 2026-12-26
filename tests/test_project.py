"""Tests for project-local (.ai/) configuration management."""

import json

from universal_ai_config.project import ProjectConfig


def _project(tmp_path):
    ai_dir = tmp_path / ".ai"
    ai_dir.mkdir()
    return ProjectConfig(project_root=tmp_path)


def test_local_mcp_round_trip(tmp_path):
    """save_mcp_config(local=True) must land in the file get_mcp_config reads."""
    pc = _project(tmp_path)
    pc.add_mcp_server("local-srv", {"command": "run"}, local=True)

    assert (tmp_path / ".ai" / "mcp-config.local.json").exists()
    merged = pc.get_mcp_config()
    assert merged["mcpServers"]["local-srv"]["command"] == "run"


def test_shared_and_local_mcp_merge(tmp_path):
    pc = _project(tmp_path)
    pc.add_mcp_server("shared-srv", {"command": "a"})
    pc.add_mcp_server("local-srv", {"command": "b"}, local=True)

    merged = pc.get_mcp_config()
    assert set(merged["mcpServers"]) == {"shared-srv", "local-srv"}


def test_project_config_inherits_workspace_layers(tmp_path):
    workspace = tmp_path / "workspace"
    repo = workspace / "repo"
    (repo / ".agents").mkdir(parents=True)
    (workspace / ".agents").mkdir()
    (workspace / ".agents" / "config.json").write_text(
        json.dumps({"permissions": {"ask": ["Exec(git push *)"]}, "timezone": "UTC"})
    )
    (repo / ".agents" / "config.json").write_text(
        json.dumps({"permissions": {"ask": ["Exec(make release)"]}})
    )
    (repo / ".agents" / "config.local.json").write_text(
        json.dumps({"timezone": "America/New_York"})
    )

    config = ProjectConfig(project_root=repo).get_project_config()

    assert config["permissions"]["ask"] == ["Exec(git push *)", "Exec(make release)"]
    assert config["timezone"] == "America/New_York"


def test_project_mcp_inherits_without_copying_parent_servers_on_write(tmp_path):
    workspace = tmp_path / "workspace"
    repo = workspace / "repo"
    (repo / ".agents").mkdir(parents=True)
    (workspace / ".agents").mkdir()
    (workspace / ".agents" / "mcp-config.json").write_text(
        json.dumps({"mcpServers": {"parent-server": {"command": "parent"}}})
    )

    pc = ProjectConfig(project_root=repo)
    pc.add_mcp_server("repo-server", {"command": "repo"})

    effective = pc.get_mcp_config()
    assert set(effective["mcpServers"]) == {"parent-server", "repo-server"}
    written = json.loads((repo / ".agents" / "mcp-config.json").read_text())
    assert set(written["mcpServers"]) == {"repo-server"}
