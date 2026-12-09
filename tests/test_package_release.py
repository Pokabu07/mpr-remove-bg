import importlib.util
import json
import sys
from pathlib import Path

import pytest

from white_background_batch.release_security import (
    ReleaseSecurityError,
    generate_private_key,
    public_key_hex,
    sign_manifest,
    verify_manifest,
)
from scripts import release_key_store

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("package_release", ROOT / "scripts" / "package_release.py")
package_release = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(package_release)


def test_release_packaging_requires_the_embedded_publishers_private_key(tmp_path, monkeypatch):
    private_key = generate_private_key()
    monkeypatch.setattr(package_release, "ROOT", tmp_path)
    monkeypatch.setattr(package_release, "UPDATE_PUBLIC_KEY_HEX", public_key_hex(private_key))
    monkeypatch.delenv("MPR_RELEASE_PRIVATE_KEY", raising=False)
    monkeypatch.setattr(package_release, "load_stored_private_key", lambda: private_key)
    monkeypatch.setattr(package_release, "verify_latest_release_key", lambda: "1.3.3")

    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / "MPR Remove BG.exe").write_bytes(b"app")
    (app_dir / "cloud_token.json").write_text("must not ship", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["package_release.py", str(app_dir)])

    package_release.main()

    output = tmp_path / "release"
    manifest_bytes = (output / "manifest.json").read_bytes()
    signature = (output / "manifest.json.sig").read_bytes()
    manifest = verify_manifest(manifest_bytes, signature, public_key_hex(private_key))
    assert manifest["version"] == package_release.__version__
    assert "cloud_token.json" not in manifest["files"]
    assert (output / f"MPR Remove BG {package_release.__version__}.zip").is_file()


def test_release_packaging_supports_a_separate_output_directory(tmp_path, monkeypatch):
    private_key = generate_private_key()
    monkeypatch.setattr(package_release, "ROOT", tmp_path)
    monkeypatch.setattr(package_release, "UPDATE_PUBLIC_KEY_HEX", public_key_hex(private_key))
    monkeypatch.setattr(package_release, "load_stored_private_key", lambda: private_key)
    monkeypatch.setattr(package_release, "verify_latest_release_key", lambda: "1.3.4")
    monkeypatch.setenv("MPR_RELEASE_PRIVATE_KEY", private_key)

    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / "MPR Remove BG.exe").write_bytes(b"app")
    output = tmp_path / "artifacts" / "1.3.5"
    monkeypatch.setattr(
        sys,
        "argv",
        ["package_release.py", str(app_dir), "--output-dir", str(output)],
    )

    package_release.main()

    assert (output / f"MPR Remove BG {package_release.__version__}.zip").is_file()
    manifest_bytes = (output / "manifest.json").read_bytes()
    signature = (output / "manifest.json.sig").read_bytes()
    manifest = verify_manifest(manifest_bytes, signature, public_key_hex(private_key))
    assert manifest["version"] == package_release.__version__


def test_published_release_key_check_verifies_tag_manifest_and_signature(monkeypatch):
    private_key = generate_private_key()
    monkeypatch.setattr(package_release, "UPDATE_PUBLIC_KEY_HEX", public_key_hex(private_key))
    manifest = {"format": 1, "version": "1.3.3", "files": {"app.exe": "a" * 64}}
    assets = {
        "https://github.com/example/manifest.json": json.dumps(manifest).encode("utf-8"),
        "https://github.com/example/manifest.json.sig": sign_manifest(manifest, private_key),
    }

    def fetch_release(repo, token):
        assert repo == package_release.UPDATE_REPO
        assert token == ""
        return {
            "tag_name": "v1.3.3",
            "assets": [
                {"name": "manifest.json", "browser_download_url": "https://github.com/example/manifest.json"},
                {
                    "name": "manifest.json.sig",
                    "browser_download_url": "https://github.com/example/manifest.json.sig",
                },
            ],
        }

    monkeypatch.setattr(package_release, "_download_release_asset", lambda url, max_bytes: assets[url])

    assert package_release.verify_latest_release_key(fetch_release) == "1.3.3"


def test_published_release_key_check_rejects_another_publisher_key(monkeypatch):
    published_key = generate_private_key()
    current_key = generate_private_key()
    monkeypatch.setattr(package_release, "UPDATE_PUBLIC_KEY_HEX", public_key_hex(current_key))
    manifest = {"format": 1, "version": "1.3.3", "files": {"app.exe": "a" * 64}}
    assets = {
        "https://github.com/example/manifest.json": json.dumps(manifest).encode("utf-8"),
        "https://github.com/example/manifest.json.sig": sign_manifest(manifest, published_key),
    }
    release = {
        "tag_name": "v1.3.3",
        "assets": [
            {"name": "manifest.json", "browser_download_url": "https://github.com/example/manifest.json"},
            {
                "name": "manifest.json.sig",
                "browser_download_url": "https://github.com/example/manifest.json.sig",
            },
        ],
    }
    monkeypatch.setattr(package_release, "_download_release_asset", lambda url, max_bytes: assets[url])

    with pytest.raises(ReleaseSecurityError, match="handtekening"):
        package_release.verify_latest_release_key(lambda repo, token: release)


def test_packaging_refuses_unverified_update_key_continuity(tmp_path, monkeypatch):
    private_key = generate_private_key()
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    monkeypatch.setattr(package_release, "ROOT", tmp_path)
    monkeypatch.setattr(package_release, "UPDATE_PUBLIC_KEY_HEX", public_key_hex(private_key))
    monkeypatch.setattr(package_release, "load_stored_private_key", lambda: private_key)
    monkeypatch.setenv("MPR_RELEASE_PRIVATE_KEY", private_key)
    monkeypatch.setattr(
        package_release,
        "verify_latest_release_key",
        lambda: (_ for _ in ()).throw(ReleaseSecurityError("signature does not match")),
    )
    monkeypatch.setattr(sys, "argv", ["package_release.py", str(app_dir)])

    with pytest.raises(SystemExit, match="manual-install-transition"):
        package_release.main()

    assert not (tmp_path / "release").exists()


def test_manual_install_transition_requires_explicit_flag(tmp_path, monkeypatch, capsys):
    private_key = generate_private_key()
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / "MPR Remove BG.exe").write_bytes(b"manual transition")
    monkeypatch.setattr(package_release, "ROOT", tmp_path)
    monkeypatch.setattr(package_release, "UPDATE_PUBLIC_KEY_HEX", public_key_hex(private_key))
    monkeypatch.setattr(package_release, "load_stored_private_key", lambda: private_key)
    monkeypatch.setenv("MPR_RELEASE_PRIVATE_KEY", private_key)
    monkeypatch.setattr(
        package_release,
        "verify_latest_release_key",
        lambda: (_ for _ in ()).throw(ReleaseSecurityError("old signature unavailable")),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["package_release.py", str(app_dir), "--manual-install-transition"],
    )

    package_release.main()

    assert "manual-install transition selected" in capsys.readouterr().err
    assert (tmp_path / "release" / f"MPR Remove BG {package_release.__version__}.zip").is_file()


@pytest.mark.parametrize("private_key", ["", "not-the-publisher-key"])
def test_release_packaging_fails_closed_without_a_matching_signing_key(tmp_path, monkeypatch, private_key):
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    monkeypatch.setattr(package_release, "ROOT", tmp_path)
    monkeypatch.setattr(package_release, "load_stored_private_key", lambda: "")
    monkeypatch.setenv("MPR_RELEASE_PRIVATE_KEY", private_key)
    monkeypatch.setattr(sys, "argv", ["package_release.py", str(app_dir)])

    with pytest.raises(SystemExit, match="MPR_RELEASE_PRIVATE_KEY|publisher key|private release"):
        package_release.main()

    assert not (tmp_path / "release").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI release key storage is Windows-only")
def test_release_key_store_protects_and_restores_the_private_key(tmp_path):
    private_key = generate_private_key()
    path = tmp_path / "release-signing-key.dpapi"

    release_key_store.store_private_key(private_key, path)

    assert private_key.encode("ascii") not in path.read_bytes()
    assert release_key_store.load_stored_private_key(path) == private_key
