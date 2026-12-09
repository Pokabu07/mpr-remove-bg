"""Tests for Runware model configuration and selection."""

import pytest
from white_background_batch.runware_models import (
    get_model,
    get_model_id,
    get_all_models,
    get_model_names,
    is_mobile_model,
    DEFAULT_MODEL,
    RUNWARE_MODELS,
)
from white_background_batch.user_preferences import (
    get_runware_model,
    set_runware_model,
    get_use_webhook,
    set_use_webhook,
)


class TestRunwareModels:
    """Test Runware model configuration."""

    def test_default_model_exists(self):
        """Test that default model is configured."""
        assert DEFAULT_MODEL in RUNWARE_MODELS
        model = get_model(DEFAULT_MODEL)
        assert model is not None
        assert model.name == "Rembg (Lokaal)"

    def test_get_model_by_key(self):
        """Test getting model by key."""
        model = get_model("briefnet_general")
        assert model.name == "BiRefNet General"
        assert model.model_id == "runware:112@5"
        assert not model.is_mobile

    def test_get_model_id(self):
        """Test getting model ID string."""
        model_id = get_model_id("briefnet_general")
        assert model_id == "runware:112@5"

    def test_get_model_id_default(self):
        """The local default model has no Runware model ID."""
        assert get_model_id() == ""

    def test_get_all_models(self):
        """Test getting all available models."""
        models = get_all_models()
        assert "rembg_local" in models
        assert "briefnet_general" in models

    def test_get_model_names(self):
        """Test getting model display names."""
        names = get_model_names()
        assert "Rembg (Lokaal)" in names
        assert "BiRefNet General" in names

    def test_mobile_model_detection(self):
        """Test that BiRefNet General is not flagged as mobile."""
        assert not is_mobile_model("briefnet_general")

    def test_model_quality_ratings(self):
        """BiRefNet General is rated at least as high as local rembg."""
        assert get_model("briefnet_general").quality >= get_model("rembg_local").quality


class TestUserPreferences:
    """Test user preference management."""

    def test_set_and_get_runware_model(self, tmp_path):
        """Test setting and getting Runware model preference."""
        set_runware_model("briefnet_general")
        model = get_runware_model()
        assert model == "briefnet_general"

    def test_set_and_get_webhook_preference(self):
        """Test setting and getting webhook preference."""
        set_use_webhook(False)
        webhook_enabled = get_use_webhook()
        assert webhook_enabled is False
        
        set_use_webhook(True)
        webhook_enabled = get_use_webhook()
        assert webhook_enabled is True

    def test_default_preferences(self):
        """Test that default preferences can be accessed."""
        # Should be able to get model without errors
        model = get_runware_model()
        # Should return something from the available models
        assert model in RUNWARE_MODELS or model == DEFAULT_MODEL
