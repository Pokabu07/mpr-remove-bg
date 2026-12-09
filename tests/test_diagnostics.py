import json

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from white_background_batch import diagnostics
from white_background_batch.app import MainWindow


def test_endpoint_must_be_https_modal_root():
    assert diagnostics.validate_endpoint("https://team--app.modal.run/") == "https://team--app.modal.run"
    for endpoint in (
        "http://team--app.modal.run",
        "https://example.com",
        "https://user:password@team--app.modal.run",
        "https://team--app.modal.run/other",
    ):
        with pytest.raises(ValueError):
            diagnostics.validate_endpoint(endpoint)


def test_reports_include_only_allowlisted_system_and_batch_fields():
    report = diagnostics.batch_report("1.2.1", 15.8, 2, 1, 12.34)

    clean = diagnostics.sanitize_report(report)

    assert clean["event"] == "batch_finished"
    assert clean["system"]["ram_gib"] == 16
    assert clean["batch"] == {"succeeded": 2, "failed": 1, "duration_seconds": 12.3}
    assert "path" not in json.dumps(clean).lower()


def test_update_reports_include_target_and_result_without_identity_fields():
    report = diagnostics.update_report("1.3.2", 16, "1.3.3", "failed", "startup")

    clean = diagnostics.sanitize_report(report)

    assert clean["app_version"] == "1.3.2"
    assert clean["event"] == "update_attempt"
    assert clean["update"] == {
        "target_version": "1.3.3",
        "result": "failed",
        "failure_stage": "startup",
    }
    report["update"]["user_name"] = "Example"
    with pytest.raises(ValueError):
        diagnostics.sanitize_report(report)


def test_report_rejects_file_paths_and_invalid_counts():
    report = diagnostics.startup_report("1.2.1", 8)
    report["source_path"] = "C:\\Users\\someone\\photo.jpg"
    with pytest.raises(ValueError):
        diagnostics.sanitize_report(report)

    invalid_batch = diagnostics.batch_report("1.2.1", 8, 101, 0, 1)
    with pytest.raises(ValueError):
        diagnostics.sanitize_report(invalid_batch)


def test_invite_code_format_and_digest():
    code = "A" * 32
    assert len(diagnostics.invite_code_digest(code)) == 64
    with pytest.raises(ValueError):
        diagnostics.validate_invite_code("short")
    assert diagnostics.validate_installation_id("0" * 32) == "0" * 32
    with pytest.raises(ValueError):
        diagnostics.validate_installation_id("not-an-id")


def test_submit_posts_only_consent_limited_report(monkeypatch):
    requests = []

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, size):
            return b'{"accepted":true}'

    def fake_urlopen(request, timeout):
        requests.append((request, timeout))
        return _Response()

    monkeypatch.setattr(diagnostics, "urlopen", fake_urlopen)
    report = diagnostics.startup_report("1.2.1", 8)

    installation_id = "0" * 32
    diagnostics.submit_report("https://team--app.modal.run", "A" * 32, installation_id, report)

    request, timeout = requests[0]
    payload = json.loads(request.data)
    assert request.method == "POST"
    assert request.full_url == "https://team--app.modal.run/ingest"
    assert payload == {
        "invite_code": "A" * 32,
        "installation_id": installation_id,
        "report": diagnostics.sanitize_report(report),
    }
    assert timeout == 5


def test_diagnostics_ui_is_removed_and_legacy_settings_are_cleared(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    settings_path = tmp_path / "settings.ini"
    monkeypatch.setattr(
        "white_background_batch.app._app_settings",
        lambda: QSettings(str(settings_path), QSettings.Format.IniFormat),
    )
    settings = QSettings(str(settings_path), QSettings.Format.IniFormat)
    legacy_settings = (
        "privacy/diagnostics_enabled",
        "privacy/diagnostics_endpoint",
        "privacy/diagnostics_code",
        "privacy/diagnostics_installation_id",
        "privacy/diagnostics_consent_version",
        "privacy/pending_update_version",
        "privacy/pending_update_result",
        "privacy/pending_update_failure_stage",
        "privacy/pending_update_id",
    )
    for key in legacy_settings:
        settings.setValue(key, "legacy-data")
    settings.sync()
    window = MainWindow()

    assert not hasattr(window, "diagnostics_choice")
    assert not hasattr(window, "_send_diagnostics")
    assert window.api_key_button.text() == "API-sleutels"
    assert all(not settings.contains(key) for key in legacy_settings)
