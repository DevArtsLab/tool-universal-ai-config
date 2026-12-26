"""Tests for project initialization behavior."""

from universal_ai_config.cli import CLI


def test_init_project_does_not_scaffold_empty_config(tmp_path, monkeypatch):
    home = tmp_path / "home"
    project = tmp_path / "project"
    (project / ".git").mkdir(parents=True)
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("AGENT_CONFIG_HOME", str(home / ".agents"))
    monkeypatch.chdir(project)

    CLI().init_project()

    assert (project / ".agents" / "AGENTS.md").exists()
    assert (project / ".agents" / "skills").is_dir()
    assert not (project / ".agents" / "config.json").exists()
