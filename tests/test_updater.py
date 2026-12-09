import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from white_background_batch import updater
from white_background_batch.release_security import generate_private_key, public_key_hex, sign_manifest
from white_background_batch.updater import (
    STAGING_MANIFEST_NAME,
    PatchUnavailable,
    UpdateInfo,
    UpdateDownloader,
    check_for_update,
    is_newer,
    parse_version,
)


def _tree(root, files):
    for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)


def _patch_setup(tmp_path, monkeypatch, patch_base, sign=False):
    old, new, release = tmp_path / "old", tmp_path / "new", tmp_path / "release"
    release.mkdir()
    _tree(old, {"a.dll": b"same", "app.pyd": b"v1", "gone.txt": b"x"})
    _tree(new, {"a.dll": b"same", "app.pyd": b"v2", "sub/new.txt": b"n"})
    base = tmp_path / "base"
    _tree(base, {"a.dll": b"same", "app.pyd": b"v0"} if patch_base else {})
    updater.build_patch(new, base, "9.9.9", release / "p.zip", release / "manifest.json")
    signature_url = ""
    if sign:
        private = generate_private_key()
        monkeypatch.setattr("white_background_batch.release_security.UPDATE_PUBLIC_KEY_HEX", public_key_hex(private))
        manifest = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
        (release / "manifest.json.sig").write_bytes(sign_manifest(manifest, private))
        signature_url = "manifest.json.sig"
    else:
        monkeypatch.setenv("MPR_ALLOW_UNSIGNED_UPDATES", "1")
        monkeypatch.setattr("white_background_batch.release_security.UPDATE_PUBLIC_KEY_HEX", "")
    monkeypatch.setattr(updater, "_download", lambda url, asset, target, token="": shutil.copy(release / url, target) or target)
    info = UpdateInfo(
        version="9.9.9",
        url="",
        asset_url="",
        manifest_url="manifest.json",
        signature_url=signature_url,
        patch_url="p.zip",
    )
    return old, info


def test_patch_downloads_only_changed_files(tmp_path, monkeypatch):
    old, info = _patch_setup(tmp_path, monkeypatch, patch_base=True)
    staging = tmp_path / "stage"
    assert updater.prepare_patch(info, old, staging) == 2
    assert sorted(p.relative_to(staging).as_posix() for p in staging.rglob("*") if p.is_file()) == [
        STAGING_MANIFEST_NAME,
        "app.pyd",
        "sub/new.txt",
    ]
    assert (staging / "app.pyd").read_bytes() == b"v2"


def test_patch_falls_back_when_install_is_too_old(tmp_path, monkeypatch):
    old, info = _patch_setup(tmp_path, monkeypatch, patch_base=True)
    (old / "a.dll").write_bytes(b"different")
    with pytest.raises(PatchUnavailable):
        updater.prepare_patch(info, old, tmp_path / "stage")


def test_signed_manifest_is_accepted(tmp_path, monkeypatch):
    old, info = _patch_setup(tmp_path, monkeypatch, patch_base=True, sign=True)
    staging = tmp_path / "stage"
    assert updater.prepare_patch(info, old, staging) == 2
    assert (staging / "app.pyd").read_bytes() == b"v2"


def test_tampered_manifest_is_rejected(tmp_path, monkeypatch):
    old, info = _patch_setup(tmp_path, monkeypatch, patch_base=True, sign=True)
    release = tmp_path / "release"
    manifest = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
    manifest["files"]["app.pyd"] = "0" * 64  # attacker changes the expected hash, signature no longer matches
    (release / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(PatchUnavailable, match="handtekening"):
        updater.prepare_patch(info, old, tmp_path / "stage")


def test_manifest_version_mismatch_is_rejected(tmp_path, monkeypatch):
    old, info = _patch_setup(tmp_path, monkeypatch, patch_base=True)
    release = tmp_path / "release"
    manifest = json.loads((release / "manifest.json").read_text(encoding="utf-8"))
    manifest["version"] = "8.0.0"
    (release / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(PatchUnavailable, match="andere versie"):
        updater.prepare_patch(info, old, tmp_path / "stage")


def test_unsigned_manifest_is_rejected_without_development_opt_in(tmp_path, monkeypatch):
    old, info = _patch_setup(tmp_path, monkeypatch, patch_base=True, sign=True)
    monkeypatch.setattr("white_background_batch.release_security.UPDATE_PUBLIC_KEY_HEX", "")
    monkeypatch.delenv("MPR_ALLOW_UNSIGNED_UPDATES", raising=False)
    with pytest.raises(PatchUnavailable, match="updatesleutel"):
        updater.prepare_patch(info, old, tmp_path / "stage")


def test_stage_candidate_overlays_removes_and_keeps_token(tmp_path, monkeypatch):
    old, info = _patch_setup(tmp_path, monkeypatch, patch_base=True)
    (old / "cloud_token.json").write_text('{"github_token": "x"}', encoding="utf-8")
    staging = tmp_path / "stage"
    updater.prepare_patch(info, old, staging)
    manifest = json.loads((staging / STAGING_MANIFEST_NAME).read_text(encoding="utf-8"))
    candidate = tmp_path / "candidate"
    updater.stage_candidate(old, staging, manifest, candidate)
    assert (candidate / "app.pyd").read_bytes() == b"v2"
    assert (candidate / "a.dll").read_bytes() == b"same"
    assert (candidate / "sub" / "new.txt").read_bytes() == b"n"
    assert not (candidate / "gone.txt").exists()  # removed: not in the new release
    assert (candidate / "cloud_token.json").exists()  # user credentials survive the update


def test_verify_full_zip_checks_hashes_against_signed_manifest(tmp_path, monkeypatch):
    import zipfile

    old, info = _patch_setup(tmp_path, monkeypatch, patch_base=True)
    new = tmp_path / "new"
    zip_path = tmp_path / "full.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for path in sorted(new.rglob("*")):
            if path.is_file():
                archive.write(path, f"MPR Remove BG/{path.relative_to(new).as_posix()}")
    updater.verify_full_zip(zip_path, info, tmp_path / "verify")
    # A tampered zip must fail.
    with zipfile.ZipFile(zip_path, "a") as archive:
        archive.writestr("MPR Remove BG/app.pyd", b"evil")
    with pytest.raises(PatchUnavailable, match="Dubbel bestand"):
        updater.verify_full_zip(zip_path, info, tmp_path / "verify2")


def test_full_zip_fallback_stages_verified_files_for_installation(tmp_path, monkeypatch):
    import zipfile

    _, info = _patch_setup(tmp_path, monkeypatch, patch_base=True, sign=True)
    new = tmp_path / "new"
    zip_path = tmp_path / "full.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for path in sorted(new.rglob("*")):
            if path.is_file():
                archive.write(path, f"MPR Remove BG/{path.relative_to(new).as_posix()}")

    staging = tmp_path / ".mpr-update-9.9.9"
    count = updater.prepare_full_update(zip_path, info, staging)

    assert count == 3
    assert (staging / STAGING_MANIFEST_NAME).is_file()
    assert (staging / "app.pyd").read_bytes() == b"v2"
    assert (staging / "sub" / "new.txt").read_bytes() == b"n"
    assert (staging / "a.dll").read_bytes() == b"same"


def test_installed_full_zip_fallback_emits_install_ready_not_manual_download(tmp_path, monkeypatch):
    old, info = _patch_setup(tmp_path, monkeypatch, patch_base=True, sign=True)
    zip_path = tmp_path / "full.zip"
    zip_path.write_bytes(b"downloaded full zip")
    monkeypatch.setattr(updater, "load_github_token", lambda: "")

    def reject_patch(*_args):
        raise PatchUnavailable("patch unavailable")

    monkeypatch.setattr(updater, "prepare_patch", reject_patch)
    monkeypatch.setattr(updater, "download_update", lambda *args: zip_path)
    staged = []

    def prepare_full(path, release, staging, token):
        staged.append(staging)
        return 3

    monkeypatch.setattr(updater, "prepare_full_update", prepare_full)
    downloader = UpdateDownloader(info, tmp_path, old)
    ready, downloaded, failed = [], [], []
    downloader.install_ready.connect(ready.append)
    downloader.finished_ok.connect(downloaded.append)
    downloader.failed.connect(failed.append)

    downloader.run()

    assert ready == [str(old.parent / ".mpr-update-9.9.9")]
    assert staged == [old.parent / ".mpr-update-9.9.9"]
    assert not downloaded
    assert not failed


def test_install_script_swaps_health_checks_and_rolls_back(tmp_path):
    script = updater._install_script(
        4321,
        tmp_path / "app",
        tmp_path / ".mpr-candidate-9.9.9",
        tmp_path / ".mpr-backup-9.9.9",
        tmp_path / ".mpr-update-9.9.9",
        tmp_path / "app" / "MPR Remove BG.exe",
        tmp_path / "health.json",
    )
    assert "@" not in script.replace("$env:MPR_UPDATE_HEALTH_FILE", "")  # every placeholder replaced
    assert "4321" in script
    assert "Rename-Item" in script and "Stop-Process" in script
    assert ".mpr-candidate-9.9.9" in script and ".mpr-backup-9.9.9" in script


@pytest.mark.skipif(sys.platform != "win32", reason="The installer uses Windows PowerShell")
def test_install_script_restores_previous_app_when_candidate_is_unhealthy(tmp_path):
    powershell = shutil.which("powershell")
    if not powershell:
        pytest.skip("Windows PowerShell is unavailable")
    app_dir = tmp_path / "MPR Remove BG"
    candidate = tmp_path / ".mpr-candidate-9.9.9"
    backup = tmp_path / ".mpr-backup-9.9.9"
    staging = tmp_path / ".mpr-update-9.9.9"
    health = tmp_path / "health.json"
    app_dir.mkdir()
    candidate.mkdir()
    staging.mkdir()
    (app_dir / "old-build.txt").write_text("trusted old build", encoding="utf-8")
    (candidate / "new-build.txt").write_text("unhealthy candidate", encoding="utf-8")
    script_path = staging.with_name(staging.name + ".ps1")
    script = (
        "function Start-Process { param([string]$FilePath, [switch]$PassThru) "
        "if ($PassThru) { return [pscustomobject]@{ HasExited = $true; Id = 12345 } } }\n"
        + updater._install_script(
            2_147_483_647,
            app_dir,
            candidate,
            backup,
            staging,
            Path(os.environ["WINDIR"]) / "System32" / "cmd.exe",
            health,
        )
    )
    script_path.write_text(script, encoding="utf-8")

    result = subprocess.run(
        [powershell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert (app_dir / "old-build.txt").read_text(encoding="utf-8") == "trusted old build"
    assert not (app_dir / "new-build.txt").exists()
    assert not backup.exists()
    assert not Path(str(app_dir) + ".failed").exists()
    assert not staging.exists()
    assert not health.exists()


def test_mark_update_healthy_writes_the_marker_once(tmp_path, monkeypatch):
    health = tmp_path / "health.json"
    monkeypatch.setenv("MPR_UPDATE_HEALTH_FILE", str(health))
    updater.mark_update_healthy()
    assert json.loads(health.read_text(encoding="utf-8"))["version"]
    updater.mark_update_healthy()  # second call is a no-op
    assert "MPR_UPDATE_HEALTH_FILE" not in __import__("os").environ


def _release(tag, **extra):
    return {
        "tag_name": tag,
        "html_url": "https://github.com/x/y/releases/tag/" + tag,
        "assets": [{"name": "MPR Remove BG 1.1.0.zip", "browser_download_url": "https://example.test/app.zip"}],
        **extra,
    }


def test_version_comparison():
    assert parse_version("v1.10.0") == (1, 10, 0)
    assert is_newer("v1.10.0", "1.9.9")
    assert is_newer("1.0.1", "1.0")
    assert not is_newer("1.0.0", "1.0")
    assert not is_newer("garbage", "1.0.0")


def test_newer_release_is_reported_with_the_zip_link():
    info = check_for_update("1.0.0", fetch=lambda repo, token: _release("v1.1.0"))
    assert info is not None
    assert info.version == "1.1.0"
    assert info.url == "https://example.test/app.zip"


def test_up_to_date_draft_prerelease_and_errors_give_no_update():
    assert check_for_update("1.1.0", fetch=lambda repo, token: _release("v1.1.0")) is None
    assert check_for_update("1.0.0", fetch=lambda repo, token: _release("v2.0.0", draft=True)) is None
    assert check_for_update("1.0.0", fetch=lambda repo, token: _release("v2.0.0", prerelease=True)) is None

    def offline(repo, token):
        raise OSError("no internet")

    assert check_for_update("1.0.0", fetch=offline) is None


def test_private_download_sends_the_token_to_github_but_not_to_the_signed_link(tmp_path):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from white_background_batch.updater import UpdateInfo, download_update

    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen[self.path] = self.headers.get("Authorization")
            if self.path == "/asset":
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{self.server.server_port}/signed")
                self.end_headers()
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"zipdata")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        info = UpdateInfo(version="1.2.0", url="", asset_url=f"http://127.0.0.1:{server.server_port}/asset")
        path = download_update(info, tmp_path, token="secret")
    finally:
        server.shutdown()

    assert path.read_bytes() == b"zipdata"
    assert seen["/asset"] == "Bearer secret"
    assert seen["/signed"] is None
