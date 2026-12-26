"""
Project-local configuration management.
"""

import json
from pathlib import Path
from typing import Optional, Dict, Any, List
from .environment import AgentEnv, find_project_root, project_dir_name
from .config import deep_merge, load_json, merge_config_layers, save_json, ConfigError


class ProjectConfig:
    """Manages project-local AI configuration."""

    def __init__(self, project_root: Optional[Path] = None, env: Optional[AgentEnv] = None):
        self.env = env or AgentEnv()
        self.project_root = project_root or find_project_root()
        # Project config dir: .agents/ preferred, legacy .ai/ still honored.
        self.ai_dir = (
            self.project_root / project_dir_name(self.project_root) if self.project_root else None
        )

    def is_in_project(self) -> bool:
        """Check if currently in a project directory."""
        return self.ai_dir is not None and self.ai_dir.exists()

    def _require_ai_dir(self) -> Path:
        """Return the project config dir (.agents/ or .ai/) or raise if not in a project."""
        if self.ai_dir is None:
            raise ConfigError("Not in a project directory")
        return self.ai_dir

    def get_project_config(self) -> Dict[str, Any]:
        """Get hierarchical project configuration with local overrides."""
        if not self.project_root:
            return {}

        chain = self.env.project_config_chain(self.project_root)
        config: Dict[str, Any] = {}

        for ai_dir in reversed(chain):
            for filename in ("config.json", "config.local.json"):
                path = ai_dir / filename
                if path.exists():
                    try:
                        config = merge_config_layers(config, load_json(path))
                    except ConfigError:
                        pass

        return config

    def save_project_config(self, config: Dict[str, Any], local: bool = False) -> None:
        """Save project configuration."""
        if not self.is_in_project():
            raise ConfigError("Not in a project directory")

        config_path = self._require_ai_dir() / ("config.local.json" if local else "config.json")
        save_json(config_path, config)

    def update_project_config(self, settings: Dict[str, Any], local: bool = False) -> None:
        """Update project configuration with new settings."""
        if not self.is_in_project():
            raise ConfigError("Not in a project directory")

        config_path = self._require_ai_dir() / ("config.local.json" if local else "config.json")

        if config_path.exists():
            existing = load_json(config_path)
            merged = deep_merge(existing, settings)
        else:
            merged = settings

        save_json(config_path, merged)

    def get_project_skills(self) -> List[Path]:
        """Get all project skill directories."""
        if not self.is_in_project():
            return []

        ai_dir = self.ai_dir
        assert ai_dir is not None
        skills_dir = ai_dir / "skills"
        if not skills_dir.exists():
            return []

        return list(skills_dir.glob("*/SKILL.md"))

    def get_project_rules(self) -> Optional[str]:
        """Get project rules content."""
        if not self.is_in_project():
            return None

        ai_dir = self.ai_dir
        assert ai_dir is not None
        rules_path = ai_dir / "AGENTS.md"
        if not rules_path.exists():
            return None

        return rules_path.read_text()

    def add_skill(self, skill_name: str, skill_content: str) -> None:
        """Add a skill to the project."""
        if not self.is_in_project():
            raise ConfigError("Not in a project directory")

        skills_dir = self._require_ai_dir() / "skills"
        skills_dir.mkdir(exist_ok=True)

        skill_dir = skills_dir / skill_name
        skill_dir.mkdir(exist_ok=True)

        skill_file = skill_dir / "SKILL.md"
        skill_file.write_text(skill_content)

    def enable_feature(self, feature: str) -> None:
        """Enable a feature for the project."""
        features = list(self.get_project_config().get("enabled_features", []))
        if feature not in features:
            features.append(feature)
        self.update_project_config({"enabled_features": features}, local=True)

    def disable_feature(self, feature: str) -> None:
        """Disable a feature for the project."""
        features = [
            f for f in self.get_project_config().get("enabled_features", []) if f != feature
        ]
        self.update_project_config({"enabled_features": features}, local=True)

    def get_mcp_config(self) -> Dict[str, Any]:
        """Get hierarchical project MCP server configuration."""
        if not self.project_root:
            return {}

        chain = self.env.project_config_chain(self.project_root)
        mcp_config: Dict[str, Any] = {}

        for ai_dir in reversed(chain):
            for filename in ("mcp-config.json", "mcp-config.local.json"):
                path = ai_dir / filename
                if path.exists():
                    try:
                        mcp_config = merge_config_layers(mcp_config, load_json(path))
                    except ConfigError:
                        pass

        return mcp_config

    def save_mcp_config(self, config: Dict[str, Any], local: bool = False) -> None:
        """Save project MCP configuration."""
        if not self.is_in_project():
            raise ConfigError("Not in a project directory")

        config_path = self._require_ai_dir() / (
            "mcp-config.local.json" if local else "mcp-config.json"
        )
        save_json(config_path, config)

    def add_mcp_server(self, name: str, server_config: Dict[str, Any], local: bool = False) -> None:
        """Add an MCP server to the project."""
        if not self.is_in_project():
            raise ConfigError("Not in a project directory")

        config_path = self._require_ai_dir() / (
            "mcp-config.local.json" if local else "mcp-config.json"
        )
        mcp_config = load_json(config_path) if config_path.exists() else {}

        if "mcpServers" not in mcp_config:
            mcp_config["mcpServers"] = {}

        mcp_config["mcpServers"][name] = server_config
        save_json(config_path, mcp_config)
