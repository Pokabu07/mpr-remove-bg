import os
import runpy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from white_background_batch.diagnostics import invite_code_digest, startup_report, update_report


@pytest.fixture
def diagnostics_service():
    pytest.importorskip("modal")
    pytest.importorskip("fastapi")
    app_path = Path(__file__).resolve().parents[1] / "cloud" / "diagnostics_app.py"
    namespace = runpy.run_path(str(app_path))
    return namespace["create_diagnostics_api"].__globals__


def test_server_accepts_only_configured_invite_code(diagnostics_service, monkeypatch):
    code = "A" * 32
    monkeypatch.setenv("MPR_DIAGNOSTICS_CODE_HASHES", invite_code_digest(code))

    assert diagnostics_service["_authorized_invite"](code)
    assert not diagnostics_service["_authorized_invite"]("B" * 32)


def test_server_purges_reports_older_than_seven_days(diagnostics_service, tmp_path):
    diagnostics_service["REPORT_ROOT"] = tmp_path
    participant_dir = tmp_path / "participant"
    participant_dir.mkdir()
    old_report = participant_dir / "old.json"
    new_report = participant_dir / "new.json"
    old_report.write_text("{}", encoding="utf-8")
    new_report.write_text("{}", encoding="utf-8")
    now = datetime.now(timezone.utc)
    old_time = (now - timedelta(days=7, seconds=1)).timestamp()
    os.utime(old_report, (old_time, old_time))

    changed = diagnostics_service["_purge_expired"](now)

    assert changed
    assert not old_report.exists()
    assert new_report.exists()


def test_dashboard_escapes_untrusted_report_values(diagnostics_service):
    html = diagnostics_service["_dashboard_html"](
        [
            {
                "received_at": "2026-01-01T00:00:00+00:00",
                "participant_id": "abc123",
                "report": {
                    "event": "startup",
                    "app_version": "1.2.2",
                    "system": {
                        "os": "Windows",
                        "os_release": "11",
                        "architecture": "x64",
                        "cpu_model": "<script>alert(1)</script>",
                        "ram_gib": 16,
                        "logical_processors": 8,
                    },
                },
            }
        ]
    )

    assert "&lt;script&gt;" in html
    assert "<script>" not in html


def test_api_accepts_limited_report_and_protects_dashboard(diagnostics_service, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    class _Volume:
        def reload(self):
            pass

        def commit(self):
            pass

    code = "A" * 32
    admin_token = "server-only-admin-token"
    monkeypatch.setenv("MPR_DIAGNOSTICS_CODE_HASHES", invite_code_digest(code))
    monkeypatch.setenv("MPR_DIAGNOSTICS_ADMIN_TOKEN", admin_token)
    monkeypatch.delenv("MPR_DIAGNOSTICS_ADMIN_USERNAME", raising=False)
    diagnostics_service["REPORT_ROOT"] = tmp_path
    diagnostics_service["volume"] = _Volume()
    client = TestClient(diagnostics_service["create_diagnostics_api"]())
    installation_id = "0" * 32
    report = startup_report("1.2.2", 16)

    response = client.post(
        "/ingest",
        json={"invite_code": code, "installation_id": installation_id, "report": report},
    )

    assert response.status_code == 200
    saved_reports = list(tmp_path.glob("*/*.json"))
    assert len(saved_reports) == 1
    assert code not in saved_reports[0].read_text(encoding="utf-8")
    assert client.get("/dashboard").status_code == 401
    assert client.get("/dashboard", auth=("admin", admin_token)).status_code == 401
    dashboard = client.get("/dashboard", auth=("Danny", admin_token))
    assert dashboard.status_code == 200
    assert "1 verslagen" in dashboard.text
    update = update_report("1.2.2", 16, "1.2.3", "failed", "startup")
    update_response = client.post(
        "/ingest",
        json={"invite_code": code, "installation_id": installation_id, "report": update},
    )
    assert update_response.status_code == 200
    dashboard = client.get("/dashboard", auth=("Danny", admin_token))
    assert "Update naar" in dashboard.text
    assert "1.2.3" in dashboard.text
    assert "failed" in dashboard.text
    assert "startup" in dashboard.text

    revoked = client.request(
        "DELETE",
        "/revoke",
        json={"invite_code": code, "installation_id": installation_id},
    )

    assert revoked.status_code == 200
    assert not list(tmp_path.glob("*/*.json"))
