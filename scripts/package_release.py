"""Zip the built app for a GitHub Release. The shared cloud token is left out on purpose.

Also writes manifest.json (hash of every file) and, with --base <older build dir>, a small
"MPR Remove BG <version>.patch.zip" with only the files that differ from that build. The app uses these
to update in place without downloading the whole zip. Upload all of them to the release.

Usage: python scripts\\package_release.py [app_dir] [--base <older build dir>] [--output-dir <directory>]
"""

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from white_background_batch import __version__  # noqa: E402
from white_background_batch.release_security import (  # noqa: E402
    UPDATE_PUBLIC_KEY_HEX,
    ReleaseSecurityError,
    public_key_hex,
    sign_manifest,
    verify_manifest,
)
from white_background_batch.updater import (  # noqa: E402
    MANIFEST_NAME,
    SIGNATURE_NAME,
    UPDATE_REPO,
    _fetch_latest_release,
    build_manifest,
    build_patch,
)
from release_key_store import load_stored_private_key  # noqa: E402

SECRET_FILES = {"cloud_token.json"}
MAX_PUBLISHED_MANIFEST_BYTES = 1_000_000


def _download_release_asset(url: str, max_bytes: int) -> bytes:
    if not url.startswith("https://github.com/"):
        raise ValueError("The published release asset URL is not a trusted GitHub URL.")
    request = Request(url, headers={"Accept": "application/octet-stream", "User-Agent": "MPR-Release-Packager"})
    with urlopen(request, timeout=20) as response:
        contents = response.read(max_bytes + 1)
    if len(contents) > max_bytes:
        raise ValueError("A published release trust asset is unexpectedly large.")
    return contents


def verify_latest_release_key(fetch_release=None, download_asset=None) -> str:
    """Require the embedded updater key to trust the latest published release before packaging."""
    fetch_release = fetch_release or _fetch_latest_release
    download_asset = download_asset or _download_release_asset
    release = fetch_release(UPDATE_REPO, "")
    assets = release.get("assets", [])
    manifests = [asset for asset in assets if asset.get("name") == MANIFEST_NAME]
    signatures = [asset for asset in assets if asset.get("name") == SIGNATURE_NAME]
    if len(manifests) != 1 or len(signatures) != 1:
        raise ReleaseSecurityError("The latest published release does not have one signed manifest and signature.")
    manifest_url = str(manifests[0].get("browser_download_url", ""))
    signature_url = str(signatures[0].get("browser_download_url", ""))
    if not manifest_url or not signature_url:
        raise ReleaseSecurityError("The latest published release is missing signed trust assets.")

    manifest_bytes = download_asset(manifest_url, MAX_PUBLISHED_MANIFEST_BYTES)
    signature = download_asset(signature_url, 64)
    if len(signature) != 64:
        raise ReleaseSecurityError("The latest published release signature has an invalid size.")
    manifest = verify_manifest(manifest_bytes, signature, UPDATE_PUBLIC_KEY_HEX)
    published_version = str(release.get("tag_name", "")).lstrip("vV")
    if manifest["version"] != published_version:
        raise ReleaseSecurityError("The latest published release tag and signed manifest disagree.")
    return published_version


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "app_dir",
        nargs="?",
        type=Path,
        default=ROOT / ".pyinstaller-dist" / "MPR Remove BG",
        help="built application directory (defaults to .pyinstaller-dist)",
    )
    parser.add_argument("--base", type=Path, help="older build directory to diff against for the patch zip")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("release"),
        help="directory for the release zip, manifest, signature and patch (defaults to release)",
    )
    parser.add_argument(
        "--manual-install-transition",
        action="store_true",
        help="explicitly package a release that existing installs may not accept as an in-app update",
    )
    args = parser.parse_args()
    app_dir, base = args.app_dir, args.base
    if not app_dir.is_absolute():
        app_dir = ROOT / app_dir
    if not app_dir.is_dir():
        raise SystemExit(f"Build the app first: {app_dir} does not exist")
    private_key = os.environ.get("MPR_RELEASE_PRIVATE_KEY", "")
    if not private_key:
        try:
            private_key = load_stored_private_key()
        except FileNotFoundError:
            pass
    if not private_key:
        raise SystemExit(
            "No release signing key is configured; set MPR_RELEASE_PRIVATE_KEY or run scripts\\release_keys.py."
        )
    try:
        if public_key_hex(private_key) != UPDATE_PUBLIC_KEY_HEX:
            raise SystemExit("MPR_RELEASE_PRIVATE_KEY does not match the publisher key embedded in the app.")
    except ReleaseSecurityError as error:
        raise SystemExit(str(error)) from error

    try:
        published_version = verify_latest_release_key()
    except (OSError, ValueError, KeyError, TypeError) as error:
        if not args.manual_install_transition:
            raise SystemExit(
                "Could not verify that the latest published release trusts this signing key; "
                f"refusing to package. For a deliberate manual-install transition only, pass "
                f"--manual-install-transition. Details: {error}"
            ) from error
        print(
            "WARNING: manual-install transition selected. Existing installations may reject this update; "
            f"verification result: {error}",
            file=sys.stderr,
        )
    else:
        print(f"Verified that the latest published release v{published_version} uses the current update key.")

    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"MPR Remove BG {__version__}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(app_dir.rglob("*")):
            if path.is_file() and path.name not in SECRET_FILES:
                archive.write(path, Path("MPR Remove BG") / path.relative_to(app_dir))
    print(target)
    manifest = output / "manifest.json"
    if base is None:
        manifest.write_text(json.dumps(build_manifest(app_dir, __version__), indent=1), encoding="utf-8")
    else:
        base = base if base.is_absolute() else ROOT / base
        patch = output / f"MPR Remove BG {__version__}.patch.zip"
        count = build_patch(app_dir, base, __version__, patch, manifest)
        print(f"{patch} ({count} bestanden)")
    print(manifest)
    signature = output / SIGNATURE_NAME
    signature.write_bytes(sign_manifest(json.loads(manifest.read_text(encoding="utf-8")), private_key))
    print(signature)


if __name__ == "__main__":
    main()
