"""Tests for layered skill-root resolution (skillroots.py)."""

from pathlib import Path

from universal_ai_config.environment import AgentEnv
from universal_ai_config.config import UnifiedConfig, save_json
from universal_ai_config.skillroots import SkillResolver


def _skill(root: Path, name: str) -> Path:
    d = root / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"# {name}\n")
    return d


def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_CONFIG_HOME", str(tmp_path / "agent-home"))
    env = AgentEnv()
    save_json(env.config / "config.json", {"skills": {}})
    return env


def _resolver(tmp_path, monkeypatch, cwd):
    env = _env(tmp_path, monkeypatch)
    return SkillResolver(env=env, config=UnifiedConfig(env), cwd=cwd)


def test_project_skill_is_project_owned(tmp_path, monkeypatch):
    proj = tmp_path / "repo"
    proj.mkdir()
    (proj / ".git").mkdir()
    _skill(proj / ".agents" / "skills", "only-here")

    r = _resolver(tmp_path, monkeypatch, proj)
    loc = r.locate("only-here")
    assert loc.owner == "project"
    assert loc.install_targets == ["installed"]


def test_shared_skill_is_source_owned(tmp_path, monkeypatch):
    proj = tmp_path / "repo"
    proj.mkdir()
    (proj / ".git").mkdir()
    _skill(tmp_path / "agent-skills" / "skills", "shared-one")

    r = _resolver(tmp_path, monkeypatch, proj)
    loc = r.locate("shared-one")
    assert loc.owner == "source"


def test_project_beats_source_on_name_collision(tmp_path, monkeypatch):
    proj = tmp_path / "repo"
    proj.mkdir()
    (proj / ".git").mkdir()
    _skill(proj / ".agents" / "skills", "dup")
    _skill(tmp_path / "agent-skills" / "skills", "dup")

    r = _resolver(tmp_path, monkeypatch, proj)
    assert r.locate("dup").owner == "project"


def test_install_copies_to_installed_root(tmp_path, monkeypatch):
    proj = tmp_path / "repo"
    proj.mkdir()
    (proj / ".git").mkdir()
    _skill(tmp_path / "agent-skills" / "skills", "shared-one")

    r = _resolver(tmp_path, monkeypatch, proj)
    steps = r.install("shared-one")
    target = tmp_path / "agent-home" / "skills" / "shared-one"
    assert (target / "SKILL.md").exists()
    assert steps[0]["action"] == "copied"


def test_project_target_is_opt_in(tmp_path, monkeypatch):
    proj = tmp_path / "repo"
    proj.mkdir()
    (proj / ".git").mkdir()
    _skill(tmp_path / "agent-skills" / "skills", "shared-one")

    r = _resolver(tmp_path, monkeypatch, proj)
    roles = [s["role"] for s in r.install_plan("shared-one")]
    assert roles == ["installed"]
    roles = [s["role"] for s in r.install_plan("shared-one", include_project=True)]
    assert roles == ["installed", "project"]


def test_env_var_overrides_source_root(tmp_path, monkeypatch):
    proj = tmp_path / "repo"
    proj.mkdir()
    (proj / ".git").mkdir()
    custom = tmp_path / "elsewhere" / "skills"
    _skill(custom, "alt")
    monkeypatch.setenv("AGENT_SKILLS_SOURCE", str(custom))

    r = _resolver(tmp_path, monkeypatch, proj)
    assert r.roots()["source"].path == custom
    assert r.locate("alt").owner == "source"


def test_symlink_only_in_dev_link_mode(tmp_path, monkeypatch):
    proj = tmp_path / "repo"
    proj.mkdir()
    (proj / ".git").mkdir()
    _skill(tmp_path / "agent-skills" / "skills", "linked")

    env = _env(tmp_path, monkeypatch)
    cfg = UnifiedConfig(env)
    unified = cfg.load_unified(include_mcp=False)
    unified["skills"]["link_mode"] = "symlink"
    cfg.save_unified(unified)

    r = SkillResolver(env=env, config=cfg, cwd=proj, environment="dev")
    assert r.link_allowed()
    steps = r.install("linked")
    assert steps[0]["mode"] == "symlink"
    assert steps[0]["target"].is_symlink()

    r2 = SkillResolver(env=env, config=cfg, cwd=proj, environment="prod")
    assert not r2.link_allowed()
