"""Tests for Runware model configuration and selection."""

from contextlib import nullcontext
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from white_background_batch import worker
from white_background_batch.worker import RunwareStatusWorker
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


def test_runware_status_probe_uses_tls_and_only_checks_host_reachability(monkeypatch):
    observed = {}

    class FakeTlsContext:
        def wrap_socket(self, connection, server_hostname):
            observed["server_hostname"] = server_hostname
            observed["connection"] = connection
            return nullcontext()

    connection = object()

    def connect(address, timeout):
        observed["address"] = address
        observed["timeout"] = timeout
        return nullcontext(connection)

    monkeypatch.setattr(worker.socket, "create_connection", connect)
    monkeypatch.setattr(worker.ssl, "create_default_context", FakeTlsContext)

    worker.check_runware_service(timeout=2.5)

    assert observed == {
        "address": ("ws-api.runware.ai", 443),
        "timeout": 2.5,
        "server_hostname": "ws-api.runware.ai",
        "connection": connection,
    }


@pytest.mark.parametrize(
    ("probe", "expected"),
    [
        (lambda: None, (True, "")),
        (lambda: (_ for _ in ()).throw(OSError("offline")), (False, "offline")),
    ],
)
def test_runware_status_worker_emits_probe_result(monkeypatch, probe, expected):
    monkeypatch.setattr(worker, "check_runware_service", probe)
    results = []
    status_worker = RunwareStatusWorker()
    status_worker.status_ready.connect(lambda online, error: results.append((online, error)))

    status_worker.run()

    assert results == [expected]


def test_runware_upload_uses_oriented_temporary_png_when_enabled(tmp_path, monkeypatch):
    source = tmp_path / "source.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (3, 2), (25, 55, 95)).save(source, exif=exif)
    uploaded_sizes = []
    png = BytesIO()
    Image.new("RGBA", (1, 1), (255, 0, 0, 255)).save(png, format="PNG")

    class FakeRequest:
        def __init__(self, **options):
            self.options = options

    class FakeRunware:
        def __init__(self, *, api_key):
            assert api_key == "test-key"

        async def connect(self):
            pass

        async def disconnect(self):
            pass

        async def imageBackgroundRemoval(self, *, removeImageBackgroundPayload):
            api_source = Path(removeImageBackgroundPayload.options["inputImage"])
            assert api_source != source
            with Image.open(api_source) as uploaded:
                uploaded_sizes.append(uploaded.size)
            return [SimpleNamespace(imageURL="https://example.test/result.png")]

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return png.getvalue()

    monkeypatch.setenv("RUNWARE_API_KEY", "test-key")
    monkeypatch.setattr(worker, "_load_runware_sdk", lambda: (FakeRunware, FakeRequest))
    monkeypatch.setattr(worker, "urlopen", lambda *_args, **_kwargs: FakeResponse())

    result = worker.remove_to_cutout_runware(source, "briefnet_general", auto_orient=True)

    assert uploaded_sizes == [(2, 3)]
    assert result.size == (1, 1)
    with Image.open(source) as original:
        assert original.size == (3, 2)
