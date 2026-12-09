"""Runware model configuration and selection."""

import os
from dataclasses import dataclass
from typing import Optional


@dataclass
class RunwareModel:
    """Runware model specification."""
    name: str
    model_id: str
    description: str
    is_mobile: bool = False
    quality: int = 95  # 0-100
    speed: int = 50    # 0-100 (100 = fastest)


# All available models - BiRefNet ALWAYS available to select
RUNWARE_MODELS = {
    "rembg_local": RunwareModel(
        name="Rembg (Lokaal)",
        model_id="",
        description="Local processing with rembg (default, no API key needed)",
        is_mobile=False,
        quality=90,
        speed=50,
    ),
    "briefnet_general": RunwareModel(
        name="BiRefNet General",
        model_id="runware:112@5",
        description="High-quality general purpose background removal (requires Runware API key)",
        is_mobile=False,
        quality=95,
        speed=40,
    ),
}

# Default model
DEFAULT_MODEL = "rembg_local"


def get_model(model_key: str) -> RunwareModel:
    """Get model by key, return default if not found."""
    return RUNWARE_MODELS.get(model_key, RUNWARE_MODELS[DEFAULT_MODEL])


def get_model_id(model_key: Optional[str] = None) -> str:
    """Get the Runware model ID string."""
    if not model_key:
        model_key = DEFAULT_MODEL
    return get_model(model_key).model_id


def get_all_models() -> dict[str, RunwareModel]:
    """Get all available models."""
    return RUNWARE_MODELS.copy()


def get_model_names() -> list[str]:
    """Get list of model display names."""
    return [model.name for model in RUNWARE_MODELS.values()]


def get_model_descriptions() -> dict[str, str]:
    """Get model descriptions for UI display."""
    return {model.name: model.description for model in RUNWARE_MODELS.values()}


def is_mobile_model(model_key: str) -> bool:
    """Check if model is a mobile/lightweight variant."""
    return get_model(model_key).is_mobile


def is_runware_model(model_key: Optional[str]) -> bool:
    """Check if model requires Runware API."""
    if not model_key or model_key == "rembg_local":
        return False
    return True

