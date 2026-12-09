import pytest
from PySide6.QtCore import QSettings

from white_background_batch import app as app_module


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """Keep tests away from the real saved settings."""
    path = str(tmp_path / "settings.ini")
    monkeypatch.setattr(app_module, "_app_settings", lambda: QSettings(path, QSettings.Format.IniFormat))
    return path
