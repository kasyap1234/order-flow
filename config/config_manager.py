"""
Configuration Manager - Handles loading and accessing configuration
"""

import yaml
from pathlib import Path
from typing import Any, Optional


class ConfigManager:
    """Manages configuration from YAML file"""

    def __init__(self, config_path: str):
        self.config_path = Path(config_path)
        self._config = {}
        self._load_config()

    def _load_config(self):
        """Load configuration from YAML file"""
        if not self.config_path.exists():
            raise FileNotFoundError(f"Config file not found: {self.config_path}")

        with open(self.config_path, "r") as f:
            self._config = yaml.safe_load(f)

    def get(self, key: str, default: Any = None) -> Any:
        """
        Get configuration value using dot notation
        Example: config.get('TrueData.username')
        """
        keys = key.split(".")
        value = self._config

        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
                if value is None:
                    return default
            else:
                return default

        return value

    def set(self, key: str, value: Any):
        """Set configuration value using dot notation"""
        keys = key.split(".")
        config = self._config

        for k in keys[:-1]:
            if k not in config:
                config[k] = {}
            config = config[k]

        config[keys[-1]] = value

    def reload(self):
        """Reload configuration from file"""
        self._load_config()

    def get_all(self) -> dict:
        """Get all configuration"""
        return self._config.copy()
