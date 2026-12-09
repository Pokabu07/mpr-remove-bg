"""Update check against GitHub Releases (public, or private with a read-only token).

Only the latest version is fetched; nothing about the user or their photos is sent.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.request import Request, urlopen

from PySide6.QtCore import QThread, Signal

from .app_log import log
from .release_security import ReleaseSecurityError, safe_archive_name, verify_manifest

UPDATE_REPO = "Pokabu07/mpr-remove-bg"
TOKEN_FILE = "cloud_token.json"  # Development only; production release assets must be public.
MANIFEST_NAME = "manifest.json"
SIGNATURE_NAME = "manifest.json.sig"
PATCH_SUFFIX = ".patch.zip"
MAX_DOWNLOAD_BYTES = 2 * 1024**3
MAX_EXTRACTED_BYTES = 4 * 1024**3


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    url: str
    asset_url: str = ""
    notes: str = ""
    manifest_url: str = ""
    manifest_asset_url: str = ""
    signature_url: str = ""
    signature_asset_url: str = ""
    patch_url: str = ""
    patch_asset_url: str = ""


def parse_version(text: str) -> tuple[int, ...] | None:
    match = re.match(r"^v?(\d+(?:\.\d+)*)", text.strip())
    return tuple(int(part) for part in match.group(1).split(".")) if match else None


def is_newer(latest: str, current: str) -> bool:
    latest_parts, current_parts = parse_version(latest), parse_version(current)
    if latest_parts is None or current_parts is None:
        return False
    length = max(len(latest_parts), len(current_parts))
    pad = lambda parts: parts + (0,) * (length - len(parts))  # noqa: E731
    return pad(latest_parts) > pad(current_parts)


def load_github_token(folders: list[Path] | None = None) -> str:
    if os.environ.get("MPR_UPDATE_TOKEN"):
        return os.environ["MPR_UPDATE_TOKEN"]
    if getattr(sys, "frozen", False):
        # A packaged build must never carry a token for a private repository; production assets are public.
        return ""
    folders = folders or [Path(sys.executable).parent, Path(os.environ.get("LOCALAPPDATA", "")) / "MPR Remove BG"]
    for folder in folders:
        try:
            token = json.loads((folder / TOKEN_FILE).read_text(encoding="utf-8-sig")).get("github_token")
        except (OSError, ValueError, AttributeError):
            continue
        if token:
            return str(token)
    return ""


def _headers(token: str, accept: str) -> dict[str, str]:
    headers = {"Accept": accept, "User-Agent": "MPR-Remove-BG"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _fetch_latest_release(repo: str, token: str = "") -> dict:
    request = Request(
        f"https://api.github.com/repos/{repo}/releases/latest",
        headers=_headers(token, "application/vnd.github+json"),
    )
    with urlopen(request, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def check_for_update(
    current: str,
    fetch: Callable[[str, str], dict] = _fetch_latest_release,
    repo: str | None = None,
    token: str | None = None,
) -> UpdateInfo | None:
    """Return the newer release, or None when up to date or when the check fails (never raises)."""
    repo = repo or os.environ.get("MPR_UPDATE_REPO") or UPDATE_REPO
    token = load_github_token() if token is None else token
    try:
        release = fetch(repo, token)
        version = str(release.get("tag_name", ""))
        if release.get("draft") or release.get("prerelease") or not is_newer(version, current):
            return None
        assets = [a for a in release.get("assets", []) if str(a.get("name", "")).lower().endswith(".zip")]
        full = [a for a in assets if not str(a.get("name", "")).lower().endswith(PATCH_SUFFIX)]
        patches = [a for a in assets if str(a.get("name", "")).lower().endswith(PATCH_SUFFIX)]
        manifests = [a for a in release.get("assets", []) if a.get("name") == MANIFEST_NAME]
        signatures = [a for a in release.get("assets", []) if a.get("name") == SIGNATURE_NAME]
        asset = full[0] if full else {}
        patch = patches[0] if patches else {}
        manifest = manifests[0] if manifests else {}
        signature = signatures[0] if signatures else {}
        return UpdateInfo(
            version=version.lstrip("vV"),
            url=str(asset.get("browser_download_url") or release["html_url"]),
            asset_url=str(asset.get("url", "")),
            notes=str(release.get("body") or ""),
            manifest_url=str(manifest.get("browser_download_url", "")),
            manifest_asset_url=str(manifest.get("url", "")),
            signature_url=str(signature.get("browser_download_url", "")),
            signature_asset_url=str(signature.get("url", "")),
            patch_url=str(patch.get("browser_download_url", "")),
            patch_asset_url=str(patch.get("url", "")),
        )
    except Exception as error:  # offline, no release yet, rate limit...
        log.info("Updatecontrole overgeslagen: %s", error)
        return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _download(url: str, asset_url: str, target: Path, token: str = "") -> Path:
    """Download one release asset to `target`. A private asset is fetched through the API, then from its signed link."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    private = bool(token and asset_url)
    request = Request(
        asset_url if private else url,
        headers=_headers(token if private else "", "application/octet-stream"),
    )
    try:
        response = urllib.request.build_opener(_NoRedirect).open(request, timeout=30)
    except urllib.error.HTTPError as error:
        location = error.headers.get("Location") if error.code in {301, 302, 303, 307, 308} else None
        if not location:
            raise
        # The signed link must not receive the GitHub token.
        response = urlopen(Request(location, headers={"User-Agent": "MPR-Remove-BG"}), timeout=30)
    try:
        declared = response.headers.get("Content-Length")
        if declared is not None and int(declared) > MAX_DOWNLOAD_BYTES:
            raise ValueError("Het updatebestand is groter dan toegestaan.")
        received = 0
        with response, partial.open("wb") as file:
            while chunk := response.read(1 << 16):
                received += len(chunk)
                if received > MAX_DOWNLOAD_BYTES:
                    raise ValueError("Het updatebestand is groter dan toegestaan.")
                file.write(chunk)
    except Exception:
        partial.unlink(missing_ok=True)
        raise
    partial.replace(target)
    return target


def download_update(info: UpdateInfo, folder: Path, token: str = "") -> Path:
    """Download the full release zip to `folder`."""
    return _download(info.url, info.asset_url, folder / f"MPR Remove BG {info.version}.zip", token)


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(app_dir: Path, version: str) -> dict:
    files = {
        path.relative_to(app_dir).as_posix(): file_hash(path)
        for path in sorted(app_dir.rglob("*"))
        if path.is_file() and path.name != TOKEN_FILE
    }
    return {"format": 1, "version": version, "files": files}


class PatchUnavailable(Exception):
    """The update cannot be applied as a patch; fall back to the full zip."""


STAGING_MANIFEST_NAME = ".mpr-release-manifest.json"


def _fetch_verified_manifest(info: UpdateInfo, staging: Path, token: str = "") -> dict:
    """Download and authenticate the release manifest; raises PatchUnavailable when it cannot be trusted."""
    if not info.manifest_url:
        raise PatchUnavailable("Deze release heeft geen manifest.")
    try:
        manifest_path = _download(info.manifest_url, info.manifest_asset_url, staging.with_name(staging.name + ".json"), token)
        manifest_bytes = manifest_path.read_bytes()
        manifest_path.unlink(missing_ok=True)
        signature = b""
        if info.signature_url:
            signature_path = _download(
                info.signature_url, info.signature_asset_url, staging.with_name(staging.name + ".sig"), token
            )
            signature = signature_path.read_bytes()
            signature_path.unlink(missing_ok=True)
        manifest = verify_manifest(manifest_bytes, signature)
    except ReleaseSecurityError as error:
        raise PatchUnavailable(str(error)) from error
    if manifest["version"] != info.version:
        raise PatchUnavailable("Het manifest hoort bij een andere versie.")
    return manifest


def prepare_patch(info: UpdateInfo, app_dir: Path, staging: Path, token: str = "") -> int:
    """Download only the files of the new version that differ from `app_dir` into `staging`; returns the file count.

    The release manifest must carry a valid publisher signature (or the explicit development opt-in) before
    anything is extracted. Verified manifest bytes are kept in the staging folder for the installer step.
    """
    if not info.patch_url:
        raise PatchUnavailable("Deze release heeft geen patch.")
    try:
        probe = app_dir / ".mpr-write-test"
        probe.write_bytes(b"")
        probe.unlink()
    except OSError as error:
        raise PatchUnavailable(f"Geen schrijfrechten in de programmamap: {error}") from error
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    manifest = _fetch_verified_manifest(info, staging, token)
    (staging / STAGING_MANIFEST_NAME).write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    needed = [
        name
        for name, digest in manifest["files"].items()
        if not (app_dir / name).is_file() or file_hash(app_dir / name) != digest
    ]
    if needed:
        patch_path = _download(info.patch_url, info.patch_asset_url, staging.with_name(staging.name + ".zip"), token)
        extracted = 0
        try:
            with zipfile.ZipFile(patch_path) as archive:
                available = set(archive.namelist())
                if not set(needed) <= available:
                    raise PatchUnavailable("Deze installatie is te oud voor de patch.")
                for name in needed:
                    safe_archive_name(name)
                    extracted += archive.getinfo(name).file_size
                    if extracted > MAX_EXTRACTED_BYTES:
                        raise PatchUnavailable("De uitgepakte update is groter dan toegestaan.")
                    target = (staging / name).resolve()
                    if staging.resolve() not in target.parents:
                        raise PatchUnavailable("Ongeldig bestand in de patch.")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(name) as source, target.open("wb") as out:
                        shutil.copyfileobj(source, out)
                    if file_hash(target) != manifest["files"][name]:
                        raise PatchUnavailable(f"Controlesom klopt niet: {name}")
        finally:
            patch_path.unlink(missing_ok=True)
    return len(needed)


def build_patch(new_dir: Path, base_dir: Path, version: str, patch_zip: Path, manifest_path: Path) -> int:
    """Write manifest.json for `new_dir` and a zip with every file that differs from `base_dir`."""
    manifest = build_manifest(new_dir, version)
    manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    changed = [
        name
        for name, digest in manifest["files"].items()
        if not (base_dir / name).is_file() or file_hash(base_dir / name) != digest
    ]
    with zipfile.ZipFile(patch_zip, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in changed:
            archive.write(new_dir / name, name)
    return len(changed)


def stage_candidate(app_dir: Path, staging: Path, manifest: dict, candidate: Path) -> None:
    """Build the complete new installation in `candidate` next to `app_dir`.

    Copies the current installation, overlays the staged files, removes files that no longer belong to the
    release, and verifies every file against the signed manifest. The user's token file is kept and is not
    covered by the manifest. Raises PatchUnavailable on any mismatch; `candidate` is then removed.
    """
    shutil.rmtree(candidate, ignore_errors=True)
    try:
        shutil.copytree(app_dir, candidate)
        for path in sorted(staging.rglob("*")):
            if path.is_file() and path.name != STAGING_MANIFEST_NAME:
                target = candidate / path.relative_to(staging).as_posix()
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
        for path in sorted(candidate.rglob("*"), reverse=True):
            if path.is_file():
                relative = path.relative_to(candidate).as_posix()
                if relative not in manifest["files"] and path.name != TOKEN_FILE:
                    path.unlink()
            elif path.is_dir() and not any(path.iterdir()):
                path.rmdir()
        wrong = [
            name
            for name, digest in manifest["files"].items()
            if not (candidate / name).is_file() or file_hash(candidate / name) != digest
        ]
        if wrong:
            raise PatchUnavailable(f"De samengestelde update klopt niet ({len(wrong)} bestanden).")
    except Exception:
        shutil.rmtree(candidate, ignore_errors=True)
        raise


def _ps_quote(path: Path | str) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def _install_script(pid: int, app_dir: Path, candidate: Path, backup: Path, staging: Path, exe: Path, health: Path) -> str:
    """PowerShell that swaps the installation after this process exits and rolls back when the new build
    does not report healthy within the timeout. Placeholders keep the code free of quoting pitfalls."""
    template = """$ErrorActionPreference = 'Stop'
$oldPid = @PID@
while (Get-Process -Id $oldPid -ErrorAction SilentlyContinue) { Start-Sleep -Milliseconds 500 }
try {
    if (Test-Path @BACKUP@) { Remove-Item @BACKUP@ -Recurse -Force }
    Rename-Item @APPDIR@ @BACKUP@
    try {
        Rename-Item @CANDIDATE@ @APPDIR@
    } catch {
        Rename-Item @BACKUP@ @APPDIR@
        throw
    }
    $env:MPR_UPDATE_HEALTH_FILE = @HEALTH@
    $newProcess = Start-Process -FilePath @EXE@ -PassThru
    $healthy = $false
    $deadline = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $deadline) {
        if (Test-Path @HEALTH@) { $healthy = $true; break }
        if ($newProcess.HasExited) { break }
        Start-Sleep -Milliseconds 500
    }
    if ($healthy) {
        Remove-Item @BACKUP@ -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item @STAGING@ -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item @HEALTH@ -Force -ErrorAction SilentlyContinue
    } else {
        if (-not $newProcess.HasExited) { Stop-Process -Id $newProcess.Id -Force -ErrorAction SilentlyContinue }
        Start-Sleep -Seconds 2
        Rename-Item @APPDIR@ (@APPDIR@ + '.failed')
        Rename-Item @BACKUP@ @APPDIR@
        Start-Process -FilePath @EXE@
        Remove-Item @STAGING@ -Recurse -Force -ErrorAction SilentlyContinue
        Remove-Item (@APPDIR@ + '.failed') -Recurse -Force -ErrorAction SilentlyContinue
    }
} finally {
    Remove-Item $PSCommandPath -Force -ErrorAction SilentlyContinue
}
"""
    return (
        template.replace("@PID@", str(pid))
        .replace("@APPDIR@", _ps_quote(app_dir))
        .replace("@CANDIDATE@", _ps_quote(candidate))
        .replace("@BACKUP@", _ps_quote(backup))
        .replace("@STAGING@", _ps_quote(staging))
        .replace("@EXE@", _ps_quote(exe))
        .replace("@HEALTH@", _ps_quote(health))
    )


def install_and_restart(staging: Path, app_dir: Path, exe: Path) -> None:
    """Stage the new build next to the installation, then swap, health-check and roll back on failure."""
    manifest_path = staging / STAGING_MANIFEST_NAME
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise PatchUnavailable(f"Het geverifieerde manifest ontbreekt in de staging-map: {error}") from error
    version = str(manifest.get("version", "update"))
    candidate = app_dir.parent / f".mpr-candidate-{version}"
    backup = app_dir.parent / f".mpr-backup-{version}"
    stage_candidate(app_dir, staging, manifest, candidate)
    health = Path(os.environ.get("TEMP", str(app_dir.parent))) / f"mpr-update-health-{os.getpid()}.json"
    health.unlink(missing_ok=True)
    script = staging.with_name(staging.name + ".ps1")
    script.write_text(_install_script(os.getpid(), app_dir, candidate, backup, staging, exe, health), encoding="utf-8")
    subprocess.Popen(  # noqa: S603
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", str(script)],
        creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def mark_update_healthy() -> None:
    """Confirm a freshly updated build started successfully; called once the main window is up."""
    health = os.environ.pop("MPR_UPDATE_HEALTH_FILE", None)
    if not health:
        return
    try:
        from . import __version__

        Path(health).write_text(json.dumps({"version": __version__}), encoding="utf-8")
    except OSError:
        log.warning("Kon de update-gezondheidsmarkering niet schrijven")


def _full_zip_relative_name(entry: zipfile.ZipInfo) -> str:
    parts = PurePosixPath(entry.filename).parts
    if len(parts) < 2 or parts[0] != "MPR Remove BG":
        raise PatchUnavailable("Onverwacht bestand in de update-zip.")
    return safe_archive_name(PurePosixPath(*parts[1:]).as_posix())


def verify_full_zip(zip_path: Path, info: UpdateInfo, staging: Path, token: str = "") -> dict:
    """Verify a downloaded full release zip against the signed manifest and return it."""
    manifest = _fetch_verified_manifest(info, staging, token)
    total = 0
    found = set()
    with zipfile.ZipFile(zip_path) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            relative = _full_zip_relative_name(entry)
            if relative in found:
                raise PatchUnavailable(f"Dubbel bestand in de update-zip: {relative}")
            found.add(relative)
            expected = manifest["files"].get(relative)
            if expected is None:
                raise PatchUnavailable(f"Onverwacht bestand in de update-zip: {relative}")
            total += entry.file_size
            if total > MAX_EXTRACTED_BYTES:
                raise PatchUnavailable("De uitgepakte update is groter dan toegestaan.")
            with archive.open(entry) as source:
                digest = hashlib.sha256()
                while chunk := source.read(1 << 20):
                    digest.update(chunk)
            if digest.hexdigest() != expected:
                raise PatchUnavailable(f"Controlesom klopt niet: {relative}")
        if found != set(manifest["files"]):
            raise PatchUnavailable("De update-zip is niet compleet.")
    return manifest


def prepare_full_update(zip_path: Path, info: UpdateInfo, staging: Path, token: str = "") -> int:
    """Verify and stage a full release zip for the normal swap-and-restart installer."""
    manifest = verify_full_zip(zip_path, info, staging, token)
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    extracted = set()
    total = 0
    try:
        with zipfile.ZipFile(zip_path) as archive:
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                relative = _full_zip_relative_name(entry)
                if relative in extracted:
                    raise PatchUnavailable(f"Dubbel bestand in de update-zip: {relative}")
                target = (staging / relative).resolve()
                if staging.resolve() not in target.parents:
                    raise PatchUnavailable("Ongeldig bestand in de update-zip.")
                target.parent.mkdir(parents=True, exist_ok=True)
                digest = hashlib.sha256()
                with archive.open(entry) as source, target.open("wb") as output:
                    while chunk := source.read(1 << 20):
                        total += len(chunk)
                        if total > MAX_EXTRACTED_BYTES:
                            raise PatchUnavailable("De uitgepakte update is groter dan toegestaan.")
                        digest.update(chunk)
                        output.write(chunk)
                if digest.hexdigest() != manifest["files"][relative]:
                    raise PatchUnavailable(f"Controlesom klopt niet: {relative}")
                extracted.add(relative)
        if extracted != set(manifest["files"]):
            raise PatchUnavailable("De update-zip is niet compleet.")
        (staging / STAGING_MANIFEST_NAME).write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return len(extracted)


class UpdateChecker(QThread):
    update_found = Signal(object)

    def __init__(self, current: str) -> None:
        super().__init__()
        self._current = current

    def run(self) -> None:
        info = check_for_update(self._current)
        if info is not None:
            log.info("Nieuwe versie beschikbaar: %s", info.version)
            self.update_found.emit(info)


class UpdateDownloader(QThread):
    """Stage a patch or verified full zip for automatic installation; dev runs download only."""

    install_ready = Signal(str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, info: UpdateInfo, folder: Path, app_dir: Path | None = None) -> None:
        super().__init__()
        self._info = info
        self._folder = folder
        self._app_dir = app_dir

    def run(self) -> None:
        token = load_github_token()
        if self._app_dir is not None:
            staging = self._app_dir.parent / f".mpr-update-{self._info.version}"
            try:
                prepare_patch(self._info, self._app_dir, staging, token)
            except Exception as error:  # incl. PatchUnavailable: use the full zip instead
                log.info("Patch niet mogelijk, volledige zip downloaden: %s", error)
                shutil.rmtree(staging, ignore_errors=True)
            else:
                self.install_ready.emit(str(staging))
                return

            try:
                path = download_update(self._info, self._folder, token)
                prepare_full_update(path, self._info, staging, token)
            except Exception as error:
                log.exception("Volledige update downloaden, verifiëren of klaarzetten mislukt")
                shutil.rmtree(staging, ignore_errors=True)
                self.failed.emit(str(error))
                return
            self.install_ready.emit(str(staging))
            return

        staging = self._folder / f".mpr-verify-{self._info.version}"
        try:
            path = download_update(self._info, self._folder, token)
            staging.mkdir(parents=True, exist_ok=True)
            verify_full_zip(path, self._info, staging, token)
        except Exception as error:
            log.exception("Update downloaden of verifiëren mislukt")
            self.failed.emit(str(error))
            return
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        self.finished_ok.emit(str(path))
