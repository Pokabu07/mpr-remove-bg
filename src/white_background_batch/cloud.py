"""Optional, experimental cloud backend (Modal). Photos are uploaded when this is used."""

import math
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from .processing import cutout_from_mask
from .secure_storage import protect_for_current_user, unprotect_for_current_user

APP_NAME = "mpr-remove-bg"
CLASS_NAME = "Remover"
PARALLEL_REQUESTS = 3
# Modal billing for the T4 + 1 CPU + 2 GB container, in USD per second (see the README).
COST_PER_SECOND = 0.000164 + 0.0000131 + 2 * 0.00000222
KEEP_WARM_SECONDS = 300
EXPECTED_COLD_START_SECONDS = 70
ACTIVITY_DICT_NAME = "mpr-remove-bg-activity"
ACTIVITY_KEY = "last_activity_at"
SERVER_STATE_KEY = "server_state"
SERVER_STATE_STARTING = "starting"
SERVER_STATE_READY = "ready"


@dataclass(frozen=True)
class CloudServerStatus:
    online: bool
    busy: bool
    last_activity_at: float | None
    starting: bool = False


def estimate_cost(seconds: float) -> float:
    """Estimated Modal cost of a batch that kept the container busy for this long, including the keep-warm tail."""
    return (max(seconds, 0.0) + KEEP_WARM_SECONDS) * COST_PER_SECOND


def format_cost(dollars: float) -> str:
    return f"${dollars:.3f}".replace(".", ",")


TOKEN_FILE = "cloud_token.json"
RUNWARE_KEY_FILE = "runware-api-key.dpapi"


class LegacyRunwareKeyCleanupError(OSError):
    """The protected key was saved, but its previous plaintext copy remains."""


def _get_token_file_path(folder: Path | None = None) -> Path:
    import os

    folder = folder or Path(os.environ.get("LOCALAPPDATA", "")) / "MPR Remove BG"
    return folder / TOKEN_FILE


def _get_runware_key_path(folder: Path | None = None) -> Path:
    import os

    if folder is not None:
        base = folder
    else:
        local_app_data = os.environ.get("LOCALAPPDATA")
        if not local_app_data:
            raise OSError("LOCALAPPDATA is not configured.")
        base = Path(local_app_data) / "MPR Remove BG"
    return base / RUNWARE_KEY_FILE


def _legacy_token_paths(folder: Path | None = None) -> list[Path]:
    import os
    import sys

    if folder is not None:
        return [folder / TOKEN_FILE]
    paths = [Path(sys.executable).parent / TOKEN_FILE]
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        paths.append(Path(local_app_data) / "MPR Remove BG" / TOKEN_FILE)
    return list(dict.fromkeys(paths))


def _legacy_runware_key(folder: Path | None = None) -> str | None:
    import json

    for token_file in _legacy_token_paths(folder):
        try:
            data = json.loads(token_file.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            api_key = data.get("runware_api_key")
            if isinstance(api_key, str) and api_key.strip():
                return api_key.strip()
    return None


def _remove_legacy_runware_keys(folder: Path | None = None) -> None:
    import json
    import os

    for token_file in _legacy_token_paths(folder):
        try:
            text = token_file.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            continue
        except OSError as error:
            raise LegacyRunwareKeyCleanupError(
                "The protected Runware key is saved, but its old token file could not be read."
            ) from error
        try:
            data = json.loads(text)
        except ValueError as error:
            if "runware_api_key" in text:
                raise LegacyRunwareKeyCleanupError(
                    "The protected Runware key is saved, but its old token file is invalid and could not be cleaned."
                ) from error
            continue
        if not isinstance(data, dict) or "runware_api_key" not in data:
            continue
        data.pop("runware_api_key")
        temporary = token_file.with_name(token_file.name + ".tmp")
        try:
            temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.replace(temporary, token_file)
        except OSError as error:
            temporary.unlink(missing_ok=True)
            raise LegacyRunwareKeyCleanupError(
                "The protected Runware key is saved, but its old plaintext copy could not be removed."
            ) from error


def load_shared_token(folder: Path | None = None) -> bool:
    """Use a Modal token file placed next to the program (never stored in the source)."""
    import json
    import os
    import sys

    if os.environ.get("MODAL_TOKEN_ID") and os.environ.get("MODAL_TOKEN_SECRET"):
        return True
    folder_given = folder is not None
    folder = folder or Path(sys.executable).parent
    folders = [folder] if folder_given else [folder, Path(os.environ.get("LOCALAPPDATA", "")) / "MPR Remove BG"]
    for candidate in folders:
        try:
            data = json.loads((candidate / TOKEN_FILE).read_text(encoding="utf-8-sig"))
            os.environ["MODAL_TOKEN_ID"] = data["token_id"]
            os.environ["MODAL_TOKEN_SECRET"] = data["token_secret"]
            return True
        except (OSError, ValueError, KeyError):
            continue
    return False


def save_runware_api_key(api_key: str, folder: Path | None = None) -> bool:
    """Protect the Runware API key for this Windows account and remove legacy plaintext copies."""
    import os

    api_key = api_key.strip()
    if not api_key or "\x00" in api_key:
        raise ValueError("Voer een geldige Runware API-sleutel in.")
    target = _get_runware_key_path(folder)
    protected = protect_for_current_user(api_key.encode("utf-8"), "MPR Remove BG Runware API key")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    try:
        temporary.write_bytes(protected)
        os.replace(temporary, target)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
    os.environ["RUNWARE_API_KEY"] = api_key
    _remove_legacy_runware_keys(folder)
    return True


def load_runware_api_key(folder: Path | None = None) -> bool:
    """Load a user-protected Runware key, migrating any legacy plaintext key."""
    import os

    from .app_log import log

    if os.environ.get("RUNWARE_API_KEY"):
        try:
            _remove_legacy_runware_keys(folder)
        except LegacyRunwareKeyCleanupError as error:
            log.warning("%s", error)
        return True

    try:
        target = _get_runware_key_path(folder)
    except OSError as error:
        log.error("Could not locate protected Runware key storage: %s", error)
        return False
    try:
        protected = target.read_bytes()
    except FileNotFoundError:
        api_key = _legacy_runware_key(folder)
        if api_key is None:
            return False
        try:
            return save_runware_api_key(api_key, folder)
        except LegacyRunwareKeyCleanupError as error:
            log.warning("%s", error)
            return bool(os.environ.get("RUNWARE_API_KEY"))
        except (OSError, ValueError) as error:
            log.error("Could not migrate the legacy Runware key to protected storage: %s", error)
            return False
    except OSError as error:
        log.error("Could not read the protected Runware key: %s", error)
        return False

    try:
        api_key = unprotect_for_current_user(protected).decode("utf-8")
    except (OSError, UnicodeError) as error:
        log.error("Could not decrypt the protected Runware key: %s", error)
        return False
    if not api_key:
        log.error("The protected Runware key is empty.")
        return False
    os.environ["RUNWARE_API_KEY"] = api_key
    try:
        _remove_legacy_runware_keys(folder)
    except LegacyRunwareKeyCleanupError as error:
        log.warning("%s", error)
    return True


def remove_runware_api_key(folder: Path | None = None) -> bool:
    """Remove the protected Runware key and any legacy plaintext copy."""
    import os

    os.environ.pop("RUNWARE_API_KEY", None)
    target = _get_runware_key_path(folder)
    target.unlink(missing_ok=True)
    _remove_legacy_runware_keys(folder)
    return True


def get_server_status() -> CloudServerStatus:
    """Read shared Modal worker state without invoking inference or waking a worker."""
    load_shared_token()
    import modal

    cls = modal.Cls.from_name(APP_NAME, CLASS_NAME)
    cls.hydrate()
    # Modal exposes class-worker stats through its backing Function in the current SDK.
    stats = cls._get_class_service_function().get_current_stats()
    online = stats.num_total_runners > 0 or stats.num_running_inputs > 0 or stats.backlog > 0
    busy = stats.num_running_inputs > 0 or stats.backlog > 0
    if not online:
        return CloudServerStatus(False, False, None)

    activity = modal.Dict.from_name(ACTIVITY_DICT_NAME, create_if_missing=True)
    server_state = activity.get(SERVER_STATE_KEY)
    if server_state not in (None, SERVER_STATE_STARTING, SERVER_STATE_READY):
        raise ValueError("Modal gaf een ongeldige serverstatus terug.")
    last_activity = activity.get(ACTIVITY_KEY)
    if last_activity is not None and (
        isinstance(last_activity, bool)
        or not isinstance(last_activity, (int, float))
        or not math.isfinite(last_activity)
    ):
        raise ValueError("Modal gaf een ongeldige activiteitstijd terug.")
    starting = server_state == SERVER_STATE_STARTING or (
        server_state is None and stats.num_total_runners > 0
    ) or (
        stats.num_total_runners == 0 and stats.num_running_inputs == 0 and stats.backlog > 0
    )
    return CloudServerStatus(
        online,
        busy,
        float(last_activity) if last_activity is not None else None,
        starting,
    )


def get_remover() -> Any:
    load_shared_token()
    import modal

    return modal.Cls.from_name(APP_NAME, CLASS_NAME)()


def warm_up() -> None:
    """Start a cloud container early so the first photo does not wait for the cold start."""
    try:
        get_remover().info.remote()
    except Exception:
        pass


def request_mask(source_path: Path, remover: Any, auto_orient: bool = False) -> bytes:
    """Upload the original file and return the foreground mask computed in the cloud."""
    if auto_orient:
        return remover.remove.remote(source_path.read_bytes(), auto_orient=True)
    return remover.remove.remote(source_path.read_bytes())


def apply_mask(source_path: Path, mask_png: bytes, auto_orient: bool = False) -> Image.Image:
    with Image.open(BytesIO(mask_png)) as opened_mask:
        mask = opened_mask.convert("L")
    with Image.open(source_path) as opened_image:
        source_image = ImageOps.exif_transpose(opened_image) if auto_orient else opened_image
        source = source_image.convert("RGBA")
    return cutout_from_mask(source, mask)
