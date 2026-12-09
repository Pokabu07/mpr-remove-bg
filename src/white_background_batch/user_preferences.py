"""User preferences for Runware model selection and processing."""

import json
import os
from pathlib import Path
from typing import Optional

from .runware_models import DEFAULT_MODEL


def get_config_dir() -> Path:
    """Get configuration directory."""
    config_dir = Path.home() / ".white_background_batch"
    config_dir.mkdir(parents=True, exist_ok=True)
    return config_dir


def get_preferences_file() -> Path:
    """Get user preferences file path."""
    return get_config_dir() / "preferences.json"


def load_preferences() -> dict:
    """Load user preferences from file."""
    prefs_file = get_preferences_file()
    if prefs_file.exists():
        try:
            with open(prefs_file, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return {}
    return {}


def save_preferences(preferences: dict) -> None:
    """Save user preferences to file."""
    prefs_file = get_preferences_file()
    prefs_file.parent.mkdir(parents=True, exist_ok=True)
    with open(prefs_file, "w") as f:
        json.dump(preferences, f, indent=2)


def get_runware_model() -> str:
    """Get user's preferred Runware model."""
    prefs = load_preferences()
    return prefs.get("runware_model", DEFAULT_MODEL)


def set_runware_model(model_key: str) -> None:
    """Set user's preferred Runware model."""
    prefs = load_preferences()
    prefs["runware_model"] = model_key
    save_preferences(prefs)


def get_use_webhook() -> bool:
    """Get user's webhook preference."""
    prefs = load_preferences()
    return prefs.get("use_webhook", True)


def set_use_webhook(enabled: bool) -> None:
    """Set user's webhook preference."""
    prefs = load_preferences()
    prefs["use_webhook"] = enabled
    save_preferences(prefs)


def get_preference(key: str, default: Optional[any] = None) -> Optional[any]:
    """Get any preference value."""
    prefs = load_preferences()
    return prefs.get(key, default)


def set_preference(key: str, value: any) -> None:
    """Set any preference value."""
    prefs = load_preferences()
    prefs[key] = value
    save_preferences(prefs)
