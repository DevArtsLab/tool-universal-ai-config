"""
Environment management for universal AI configuration.
All agent-related data is consolidated under ~/.agents/
"""

import os
import platform
import warnings
from pathlib import Path
from typing import List, Optional, Tuple


class SecurityWarning(UserWarning):
    """Configuration was found in a location not owned by the current user."""


PROJECT_DIR_DEFAULT = ".agents"
PROJECT_DIR_LEGACY = ".ai"


def project_dir_names() -> Tuple[str, ...]:
    """Project config dir names, in precedence order.

    Override with the AGENT_PROJECT_DIRS env var (comma-separated names).
    The first entry is the default created by `ai-config init-project`.
    Defaults to .agents/ plus the legacy .ai/.
    """
    raw = os.getenv("AGENT_PROJECT_DIRS")
    if raw:
        names = tuple(n.strip() for n in raw.split(",") if n.strip())
        if names:
            return names
    return (PROJECT_DIR_DEFAULT, PROJECT_DIR_LEGACY)


def project_dir_name(root: Path) -> str:
    """Resolve the project config dir under root.

    Return the first configured name that exists under root; default to the
    first configured name when none exist yet.
    """
    names = project_dir_names()
    for name in names:
        if (root / name).is_dir():
            return name
    return names[0]


def _dir_owned_by_user(path: Path) -> Optional[bool]:
    """True/False from st_uid vs getuid; None when ownership is unverifiable."""
    getuid = getattr(os, "getuid", None)
    if getuid is None:
        return None
    try:
        return bool(path.stat().st_uid == getuid())
    except OSError:
        return False


def _trusted_ai_dir(ai_dir: Path) -> bool:
    """A project config dir (.agents/ or .ai/) is trusted only when both it
    and its parent are owned by the current user, so another user can
    neither write into it nor replace it. Prevents config injection from
    shared directories (CWE-427)."""
    owned_ai = _dir_owned_by_user(ai_dir)
    owned_parent = _dir_owned_by_user(ai_dir.parent)
    if owned_ai is None or owned_parent is None:
        warnings.warn(
            f"Cannot verify ownership of {ai_dir} on this platform; "
            "loading it anyway. Ensure it is in a directory you trust.",
            SecurityWarning,
            stacklevel=3,
        )
        return True
    if owned_ai and owned_parent:
        return True
    warnings.warn(
        f"Skipping untrusted project config {ai_dir}: " "it is not owned by the current user.",
        SecurityWarning,
        stacklevel=3,
    )
    return False


class AgentEnv:
    """Manages the ~/.agents directory structure for AI agent configuration."""

    def __init__(self, app_name: str = "agent", base: Optional[Path] = None):
        self.app_name = app_name
        self.home = Path.home()
        self.system = platform.system()

        # Base directory: explicit override, AGENT_CONFIG_HOME, or ~/.agents
        if base is not None:
            self.base = Path(base)
        else:
            agent_base = os.getenv("AGENT_CONFIG_HOME")
            if agent_base:
                self.base = Path(agent_base)
            else:
                self.base = self.home / ".agents"

    @property
    def base_dir(self) -> Path:
        """Base agent directory."""
        return self.base

    @property
    def config(self) -> Path:
        """User configurations, prompts, and credentials."""
        return self.base / "config"

    @property
    def rules(self) -> Path:
        """Master rules file, at the root of the governed scope (the
        AGENTS.md convention). `ai-config init` relocates a legacy
        <base>/config/AGENTS.md here."""
        return self.base / "AGENTS.md"

    @property
    def skills(self) -> Path:
        """Shared skills directory."""
        return self.base / "skills"

    @property
    def data(self) -> Path:
        """Persistent storage like long-term memory vector stores."""
        return self.base / "data"

    @property
    def state(self) -> Path:
        """Dynamic runtime data like chat history and logs."""
        return self.base / "state"

    @property
    def cache(self) -> Path:
        """Non-essential data like model caches and temporary embeddings."""
        return self.base / "cache"

    def project_config(self, cwd: Optional[Path] = None) -> Optional[Path]:
        """Nearest project config directory (names from project_dir_names())
        from the current working directory.

        Only directories owned by the current user are trusted; configs
        in directories owned by other users are skipped to prevent injection
        from shared workspaces.
        """
        chain = self.project_config_chain(cwd)
        return chain[0] if chain else None

    def project_config_chain(self, cwd: Optional[Path] = None) -> List[Path]:
        """Project config directories from nearest to outermost ancestor.

        The walk is independent of git project roots: a workspace-level
        `.agents/` directory remains in scope inside nested repositories, while
        nearer repository config keeps higher precedence.
        """
        start = Path(cwd) if cwd else Path.cwd()
        chain = []

        current = start
        while current != current.parent:
            for name in project_dir_names():
                ai_dir = current / name
                if ai_dir.exists() and _trusted_ai_dir(ai_dir):
                    chain.append(ai_dir)
                    break
            current = current.parent

        return chain

    def initialize_dirs(self) -> List[Path]:
        """Creates the directory structure safely."""
        dirs = [self.base, self.config, self.skills, self.data, self.state, self.cache]
        created = []

        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)
            created.append(d)

        # Create subdirectories
        (self.data / "memory").mkdir(exist_ok=True)
        (self.data / "plugins").mkdir(exist_ok=True)
        (self.state / "logs").mkdir(exist_ok=True)
        (self.state / "history").mkdir(exist_ok=True)
        (self.cache / "models").mkdir(exist_ok=True)
        (self.cache / "venv").mkdir(exist_ok=True)

        return created

    def get_config_precedence(self, cwd: Optional[Path] = None) -> List[Path]:
        """Return config paths in precedence order (highest to lowest).

        Each `.agents/` or `.ai/` layer contributes its local override followed
        by its shared config. Nearer layers outrank outer workspace layers;
        every project layer outranks the user config.
        """
        precedence = []

        for project_dir in self.project_config_chain(cwd):
            precedence.append(project_dir / "config.local.json")
            precedence.append(project_dir / "config.json")

        precedence.append(self.config / "config.json")

        return [p for p in precedence if p.exists()]


def find_project_root(cwd: Optional[Path] = None) -> Optional[Path]:
    """Find project root by looking for .git, .jj, or a project config dir
    (.agents/ or legacy .ai/).

    Only directories owned by the current user are trusted, so project
    config cannot be injected from a shared location (CWE-427).
    """
    start = Path(cwd) if cwd else Path.cwd()
    current = start

    while current != current.parent:
        for name in project_dir_names():
            ai_dir = current / name
            if ai_dir.exists():
                if _trusted_ai_dir(ai_dir):
                    return current
                break
        else:
            if (current / ".git").exists() or (current / ".jj").exists():
                owned = _dir_owned_by_user(current)
                if owned is True:
                    return current
                if owned is None:
                    warnings.warn(
                        f"Cannot verify ownership of {current} on this platform; "
                        "using it anyway. Ensure it is a directory you trust.",
                        SecurityWarning,
                        stacklevel=2,
                    )
                    return current
                warnings.warn(
                    f"Skipping untrusted project root {current}: "
                    "it is not owned by the current user.",
                    SecurityWarning,
                    stacklevel=2,
                )
        current = current.parent

    return None
