"""Local error log. Nothing is uploaded; the user can send the file when asking for help."""

import logging
import os
import platform
import re
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOGGER_NAME = "mpr"
LOG_FILE_NAME = "mpr-remove-bg.log"
MAX_LOG_BYTES = 512_000
LOG_BACKUPS = 3
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)(['\"]?(?:api[_-]?key|access[_-]?token|refresh[_-]?token|authorization|password|secret|token)"
    r"['\"]?\s*[:=]\s*['\"]?)([^'\"\s,;}]+)"
)

log = logging.getLogger(LOGGER_NAME)
log.addHandler(logging.NullHandler())


def log_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "MPR Remove BG" / "logs"


def setup_logging(version: str, directory: Path | None = None) -> Path | None:
    """Start writing to the rotating log file. Returns the log folder, or None if it cannot be written."""
    directory = directory or log_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            directory / LOG_FILE_NAME, maxBytes=MAX_LOG_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8"
        )
    except OSError:
        return None
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.setLevel(logging.INFO)
    log.addHandler(handler)
    _install_exception_hooks()
    log.info("Start MPR Remove BG %s | Python %s | %s", version, platform.python_version(), platform.platform())
    return directory


def support_log_text(directory: Path | None = None) -> str:
    """Return recent logs with credentials, user paths, and photo filenames redacted."""
    folder = directory or log_dir()
    paths = [folder / f"{LOG_FILE_NAME}.{index}" for index in range(LOG_BACKUPS, 0, -1)]
    paths.append(folder / LOG_FILE_NAME)
    entries = []
    for path in paths:
        try:
            contents = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        entries.append(f"--- {path.name} ---\n{_redact_support_log(contents)}")
    return "\n".join(entries)


def _redact_support_log(contents: str) -> str:
    contents = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*", "Bearer [REDACTED]", contents)
    contents = _SECRET_ASSIGNMENT.sub(r"\1[REDACTED]", contents)
    contents = re.sub(r"(?i)\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{20,})\b", "[REDACTED]", contents)
    contents = re.sub(r'(?i)"[A-Z]:\\Users\\[^"]*"', '"[USER_PATH]"', contents)
    contents = re.sub(r"(?i)'[A-Z]:\\Users\\[^']*'", "'[USER_PATH]'", contents)
    contents = re.sub(r"(?i)\b[A-Z]:\\Users\\[^\r\n]*", "[USER_PATH]", contents)
    contents = re.sub(r"(?im)(source=)[^\r\n,]+", r"\1[FILENAME]", contents)
    contents = re.sub(r"(?im)(request submitted for ).+", r"\1[FILENAME]", contents)
    contents = re.sub(r"(?im)(Foto mislukt \()[^)]*(\):)", r"\1[FILENAME]\2", contents)
    contents = re.sub(r"(?im)(Bewerken niet mogelijk \()[^)]*(\):)", r"\1[FILENAME]\2", contents)
    return re.sub(r"(?im)(foto \d+ van \d+ \()[^)]*(\))", r"\1[FILENAME]\2", contents)


def _install_exception_hooks() -> None:
    previous = sys.excepthook

    def log_uncaught(exc_type, exc_value, exc_traceback) -> None:
        log.critical("Onverwachte fout", exc_info=(exc_type, exc_value, exc_traceback))
        previous(exc_type, exc_value, exc_traceback)

    def log_thread_exception(args: threading.ExceptHookArgs) -> None:
        name = args.thread.name if args.thread else "onbekend"
        log.critical("Onverwachte fout in thread %s", name, exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = log_uncaught
    threading.excepthook = log_thread_exception
