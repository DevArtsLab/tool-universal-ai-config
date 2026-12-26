"""
Layered skill-root resolution.

A skill has exactly one source of truth and zero or more install targets.
This module resolves which root owns a skill and how copies (or links, in
dev) should be materialized downstream.

Roots, in discovery order:

- project: <project>/.agents/skills - project-only skills authored in-repo
- source: the shared authoring root (e.g. a lab skills repo); resolved from
  config, AGENT_SKILLS_SOURCE, or by scanning upward for a skills repo
- installed: env.skills (AGENT_CONFIG_HOME/skills or ~/.agents/skills) -
  where agent sessions actually read installed copies
- remote: an upstream git ref (e.g. "Owner/repo") used only for refresh
  hints, never as a local path

Paths are never hardcoded: every root comes from config, an env var, or
auto-detection. Environments (dev/preview/prod per foundation environment-model S7) may override roots
and link_mode through the `environments` block in unified config.
"""

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .config import UnifiedConfig, load_json, ConfigError
from .environment import AgentEnv, find_project_root, project_dir_name

# Root roles in precedence order for ownership: the first root in this list
# that contains <name>/SKILL.md owns the skill.
OWNERSHIP_ORDER = ("project", "source", "installed")

# Install targets, in order, once ownership is known. The "project" root is
# never a default target: vendoring a shared skill into a repo is an
# explicit opt-in (see install(include_project=True)).
INSTALL_ORDER = {
    "project": ("installed",),
    "source": ("installed",),
    "installed": (),
}

VALID_LINK_MODES = ("copy", "symlink")
ENVIRONMENTS = ("dev", "preview", "prod")


@dataclass
class SkillRoot:
    """One candidate location for skills."""

    name: str
    path: Optional[Path]
    configured: str  # "config", "env", "auto", "unset"

    @property
    def exists(self) -> bool:
        return self.path is not None and self.path.is_dir()


@dataclass
class SkillLocation:
    """Where a skill was found and what should happen to it."""

    name: str
    owner: Optional[str] = None  # root role that owns it, or None if missing
    found_in: Dict[str, Path] = field(default_factory=dict)
    install_targets: List[str] = field(default_factory=list)


class SkillResolver:
    """Resolves skill roots and ownership for a project/user context."""

    def __init__(
        self,
        env: Optional[AgentEnv] = None,
        config: Optional[UnifiedConfig] = None,
        cwd: Optional[Path] = None,
        environment: Optional[str] = None,
    ):
        self.env = env or AgentEnv()
        self.config = config or UnifiedConfig(self.env)
        self.cwd = cwd or Path.cwd()
        self.environment = environment or os.getenv("AGENT_ENV") or "dev"
        self.project_root = find_project_root(self.cwd)

    # -- config --------------------------------------------------------

    def _skills_cfg(self) -> Dict:
        unified = self.config.load_unified(include_mcp=False)
        skills = unified.get("skills", {})
        envs = skills.get("environments", {})
        env_over = envs.get(self.environment, {}) if isinstance(envs, dict) else {}
        merged = dict(skills)
        merged.pop("environments", None)
        merged.update(env_over)
        return merged

    def _cfg_value(self, key: str, default: str = "auto") -> str:
        roots = self._skills_cfg().get("roots", {})
        value = roots.get(key, default)
        return str(value) if value is not None else default

    # -- root resolution -------------------------------------------------

    def _find_source_root(self) -> Optional[Path]:
        """Auto-detect the shared skills source: walk up from the project
        root looking for a directory named like a skills repo containing
        skills/<name>/SKILL.md entries."""
        start = self.project_root or self.cwd
        current = start
        while current != current.parent:
            for cand in (current / "agent-skills" / "skills", current / "skills"):
                if cand.is_dir() and any(cand.glob("*/SKILL.md")):
                    return cand
            current = current.parent
        return None

    def roots(self) -> Dict[str, SkillRoot]:
        """Resolve every root to a concrete path (or None)."""
        result: Dict[str, SkillRoot] = {}

        # project: <project>/.agents/skills
        pconf = self._cfg_value("project")
        ppath: Optional[Path] = None
        pfrom = "auto"
        if pconf != "auto":
            ppath = Path(pconf).expanduser()
            pfrom = "config"
        elif self.project_root:
            ppath = self.project_root / project_dir_name(self.project_root) / "skills"
        result["project"] = SkillRoot("project", ppath, pfrom if pconf != "auto" else "auto")

        # source: config > AGENT_SKILLS_SOURCE > auto-detect
        sconf = self._cfg_value("source")
        env_src = os.getenv("AGENT_SKILLS_SOURCE")
        spath: Optional[Path] = None
        sfrom = "auto"
        if sconf != "auto":
            spath = Path(sconf).expanduser()
            sfrom = "config"
        elif env_src:
            spath = Path(env_src).expanduser()
            sfrom = "env"
        else:
            spath = self._find_source_root()
        result["source"] = SkillRoot("source", spath, sfrom)

        # installed: config > env.skills
        iconf = self._cfg_value("installed")
        if iconf != "auto":
            result["installed"] = SkillRoot("installed", Path(iconf).expanduser(), "config")
        else:
            result["installed"] = SkillRoot("installed", self.env.skills, "auto")

        # remote: config only; informational
        rconf = self._cfg_value("remote", "")
        result["remote"] = SkillRoot("remote", None, "config" if rconf else "unset")
        self._remote_ref = rconf

        return result

    @property
    def remote_ref(self) -> str:
        return getattr(self, "_remote_ref", self._cfg_value("remote", ""))

    @property
    def link_mode(self) -> str:
        mode = self._skills_cfg().get("link_mode", os.getenv("AGENT_SKILL_LINK_MODE", "copy"))
        return mode if mode in VALID_LINK_MODES else "copy"

    def link_allowed(self) -> bool:
        """Symlinks permitted only in dev (local), matching the
        lab rule of pure installs in shared locations."""
        return self.environment == "dev" and self.link_mode == "symlink"

    # -- ownership ------------------------------------------------------

    def _skills_in(self, root: SkillRoot) -> List[str]:
        if root.path is None or not root.exists:
            return []
        return sorted(p.parent.name for p in root.path.glob("*/SKILL.md"))

    def locate(self, name: str, roots: Optional[Dict[str, SkillRoot]] = None) -> SkillLocation:
        """Find where a skill lives and which root owns it."""
        roots = roots or self.roots()
        loc = SkillLocation(name=name)
        for role in OWNERSHIP_ORDER:
            root = roots.get(role)
            if root and root.path and root.exists and (root.path / name / "SKILL.md").exists():
                loc.found_in[role] = root.path / name
        for role in OWNERSHIP_ORDER:
            if role in loc.found_in:
                loc.owner = role
                loc.install_targets = list(INSTALL_ORDER.get(role, ()))
                break
        return loc

    def list_all(self) -> List[SkillLocation]:
        """Union of skill names across all roots, each with its owner."""
        roots = self.roots()
        names = set()
        for role in OWNERSHIP_ORDER:
            names.update(self._skills_in(roots[role]))
        return [self.locate(n, roots) for n in sorted(names)]

    # -- materialization --------------------------------------------------

    def install_plan(self, name: str, include_project: bool = False) -> List[Dict]:
        """Ordered targets for materializing a skill downstream."""
        loc = self.locate(name)
        if loc.owner is None:
            raise ConfigError(f"Skill not found in any root: {name}")
        roots = self.roots()
        targets = list(loc.install_targets)
        if include_project and loc.owner == "source" and "project" not in targets:
            targets.append("project")
        plan = []
        for target_role in targets:
            target_root = roots.get(target_role)
            if target_root is None or target_root.path is None:
                continue
            mode = "symlink" if (self.link_allowed() and target_role != "source") else "copy"
            plan.append(
                {
                    "role": target_role,
                    "target": target_root.path / name,
                    "mode": mode,
                    "exists": (target_root.path / name).exists(),
                }
            )
        return plan

    def install(
        self, name: str, dry_run: bool = False, include_project: bool = False
    ) -> List[Dict]:
        """Materialize a skill into its install targets.

        Copy is the default everywhere. Symlinks are used only when
        link_allowed() (dev environment + link_mode: symlink), matching the
        lab rule of pure installs in shared locations. include_project
        additionally vendors a source-owned skill into the project
        .agents/skills dir (explicit opt-in).
        """
        loc = self.locate(name)
        plan = self.install_plan(name, include_project=include_project)
        if loc.owner is None:
            raise ConfigError(f"Skill not found in any root: {name}")
        src_dir = loc.found_in[loc.owner]
        done = []
        for step in plan:
            target: Path = step["target"]
            if step["exists"]:
                step["action"] = "skipped (already present)"
                done.append(step)
                continue
            if dry_run:
                step["action"] = f"would {step['mode']}"
                done.append(step)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if step["mode"] == "symlink":
                target.symlink_to(src_dir)
                step["action"] = "symlinked"
            else:
                shutil.copytree(src_dir, target)
                step["action"] = "copied"
            done.append(step)
        return done

    # -- interactive configuration ---------------------------------------

    def configure_interactive(self) -> Dict:
        """Prompt for root overrides and link_mode; write to unified config."""
        current = self._skills_cfg()
        roots = current.get("roots", {})
        answers: Dict = {}
        for key in ("project", "source", "installed", "remote"):
            cur = roots.get(key, "auto" if key != "remote" else "")
            try:
                raw = input(f"{key} root [{cur or 'auto'}]: ").strip()
            except (EOFError, KeyboardInterrupt):
                raw = ""
            if raw:
                answers[key] = raw
            elif key != "remote":
                answers[key] = cur or "auto"
        try:
            mode = input("link_mode (copy|symlink) [copy]: ").strip() or "copy"
        except (EOFError, KeyboardInterrupt):
            mode = "copy"
        if mode not in VALID_LINK_MODES:
            mode = "copy"

        unified = self.config.load_unified(include_mcp=False)
        skills = unified.setdefault("skills", {})
        skills.setdefault("roots", {})
        skills["roots"].update(answers)
        skills["link_mode"] = mode
        self.config.save_unified(unified)
        return {"roots": skills["roots"], "link_mode": mode}
