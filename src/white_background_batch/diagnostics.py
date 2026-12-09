"""Opt-in, privacy-limited diagnostic reports."""

import hashlib
import json
import os
import platform
import re
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

MAX_REPORT_BYTES = 4096
_INVITE_CODE_PATTERN = re.compile(r"[A-Za-z0-9_-]{24,128}\Z")
_INSTALLATION_ID_PATTERN = re.compile(r"[a-f0-9]{32}\Z")
_VERSION_PATTERN = re.compile(r"[A-Za-z0-9.+-]{1,32}\Z")
_OPERATING_SYSTEMS = {"Windows", "Darwin", "Linux"}


def validate_endpoint(endpoint: str) -> str:
    if not isinstance(endpoint, str):
        raise ValueError("Voer een geldige Modal-HTTPS-URL in.")
    endpoint = endpoint.strip()
    parsed = urlsplit(endpoint)
    if (
        parsed.scheme != "https"
        or not parsed.netloc
        or parsed.hostname is None
        or not parsed.hostname.lower().endswith(".modal.run")
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Voer een beveiligde HTTPS-basis-URL in zonder pad.")
    return endpoint.rstrip("/")


def validate_invite_code(code: str) -> str:
    if not isinstance(code, str):
        raise ValueError("De uitnodigingscode heeft een ongeldig formaat.")
    code = code.strip()
    if not _INVITE_CODE_PATTERN.fullmatch(code):
        raise ValueError("De uitnodigingscode heeft een ongeldig formaat.")
    return code


def invite_code_digest(code: str) -> str:
    return hashlib.sha256(validate_invite_code(code).encode("ascii")).hexdigest()


def validate_installation_id(installation_id: str) -> str:
    if not isinstance(installation_id, str) or not _INSTALLATION_ID_PATTERN.fullmatch(installation_id):
        raise ValueError("Ongeldige installatie-ID.")
    return installation_id


def system_stats(total_ram_gib: float | None) -> dict[str, object]:
    ram_bucket = None if total_ram_gib is None else max(1, round(total_ram_gib / 2) * 2)
    return {
        "os": platform.system(),
        "os_release": platform.release()[:32],
        "architecture": platform.machine()[:32],
        "cpu_model": (platform.processor() or "unknown")[:80],
        "logical_processors": os.cpu_count() or 0,
        "ram_gib": ram_bucket,
    }


def startup_report(version: str, total_ram_gib: float | None) -> dict[str, object]:
    return {"event": "startup", "app_version": version, "system": system_stats(total_ram_gib)}


def batch_report(
    version: str,
    total_ram_gib: float | None,
    succeeded: int,
    failed: int,
    duration_seconds: float,
) -> dict[str, object]:
    return {
        "event": "batch_finished",
        "app_version": version,
        "system": system_stats(total_ram_gib),
        "batch": {
            "succeeded": succeeded,
            "failed": failed,
            "duration_seconds": round(duration_seconds, 1),
        },
    }


def update_report(
    version: str,
    total_ram_gib: float | None,
    target_version: str,
    result: str,
    failure_stage: str | None = None,
) -> dict[str, object]:
    return {
        "event": "update_attempt",
        "app_version": version,
        "system": system_stats(total_ram_gib),
        "update": {
            "target_version": target_version,
            "result": result,
            "failure_stage": failure_stage,
        },
    }


def sanitize_report(report: object) -> dict[str, object]:
    allowed_fields = {"event", "app_version", "system", "batch", "update"}
    if not isinstance(report, dict) or set(report) - allowed_fields:
        raise ValueError("Ongeldig diagnoseverslag.")
    event = report.get("event")
    version = report.get("app_version")
    system = report.get("system")
    if (
        not isinstance(event, str)
        or event not in {"startup", "batch_finished", "update_attempt"}
        or not isinstance(version, str)
        or not _VERSION_PATTERN.fullmatch(version)
    ):
        raise ValueError("Ongeldig diagnoseverslag.")
    if not isinstance(system, dict) or set(system) != {
        "os",
        "os_release",
        "architecture",
        "cpu_model",
        "logical_processors",
        "ram_gib",
    }:
        raise ValueError("Ongeldige systeemgegevens.")

    operating_system = system["os"]
    if not isinstance(operating_system, str):
        raise ValueError("Ongeldige systeemgegevens.")
    if operating_system not in _OPERATING_SYSTEMS:
        raise ValueError("Niet-ondersteund besturingssysteem.")
    os_release = system["os_release"]
    architecture = system["architecture"]
    cpu_model = system["cpu_model"]
    processors = system["logical_processors"]
    ram_gib = system["ram_gib"]
    if (
        not isinstance(operating_system, str)
        or not isinstance(os_release, str)
        or len(os_release) > 32
        or not isinstance(architecture, str)
        or len(architecture) > 32
        or not isinstance(cpu_model, str)
        or len(cpu_model) > 80
        or not isinstance(processors, int)
        or isinstance(processors, bool)
        or not 0 <= processors <= 256
        or (
            ram_gib is not None
            and (not isinstance(ram_gib, int) or isinstance(ram_gib, bool) or not 1 <= ram_gib <= 1024)
        )
    ):
        raise ValueError("Ongeldige systeemgegevens.")

    clean: dict[str, object] = {
        "event": event,
        "app_version": version,
        "system": {
            "os": operating_system,
            "os_release": os_release,
            "architecture": architecture,
            "cpu_model": cpu_model,
            "logical_processors": processors,
            "ram_gib": ram_gib,
        },
    }
    if event == "startup":
        if "batch" in report or "update" in report:
            raise ValueError("Ongeldig diagnoseverslag.")
        return clean

    if event == "batch_finished":
        if "update" in report:
            raise ValueError("Ongeldig diagnoseverslag.")
        batch = report.get("batch")
        if not isinstance(batch, dict) or set(batch) != {"succeeded", "failed", "duration_seconds"}:
            raise ValueError("Ongeldige batchgegevens.")
        succeeded = batch["succeeded"]
        failed = batch["failed"]
        duration = batch["duration_seconds"]
        if (
            not isinstance(succeeded, int)
            or isinstance(succeeded, bool)
            or not isinstance(failed, int)
            or isinstance(failed, bool)
            or succeeded < 0
            or failed < 0
            or not 1 <= succeeded + failed <= 100
            or not isinstance(duration, (int, float))
            or isinstance(duration, bool)
            or not 0 <= duration <= 86_400
        ):
            raise ValueError("Ongeldige batchgegevens.")
        clean["batch"] = {
            "succeeded": succeeded,
            "failed": failed,
            "duration_seconds": round(float(duration), 1),
        }
        return clean

    if "batch" in report:
        raise ValueError("Ongeldig diagnoseverslag.")
    update = report.get("update")
    if not isinstance(update, dict) or set(update) != {"target_version", "result", "failure_stage"}:
        raise ValueError("Ongeldige updategegevens.")
    target_version = update["target_version"]
    result = update["result"]
    failure_stage = update["failure_stage"]
    if (
        not isinstance(target_version, str)
        or not _VERSION_PATTERN.fullmatch(target_version)
        or not isinstance(result, str)
        or result not in {"started", "succeeded", "failed", "manual_download"}
        or (
            failure_stage is not None
            and (
                not isinstance(failure_stage, str)
                or failure_stage not in {"download", "preparation", "startup"}
            )
        )
        or (result == "failed") != (failure_stage is not None)
    ):
        raise ValueError("Ongeldige updategegevens.")
    clean["update"] = {
        "target_version": target_version,
        "result": result,
        "failure_stage": failure_stage,
    }
    return clean


def submit_report(endpoint: str, invite_code: str, installation_id: str, report: object) -> None:
    base_url = validate_endpoint(endpoint)
    code = validate_invite_code(invite_code)
    installation = validate_installation_id(installation_id)
    clean_report = sanitize_report(report)
    data = json.dumps(
        {"invite_code": code, "installation_id": installation, "report": clean_report},
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    if len(data) > MAX_REPORT_BYTES:
        raise ValueError("Diagnoseverslag is te groot.")
    request = Request(
        f"{base_url}/ingest",
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "MPR-Remove-BG-Diagnostics"},
        method="POST",
    )
    with urlopen(request, timeout=5) as response:
        response.read(1024)


def revoke_reports(endpoint: str, invite_code: str, installation_id: str) -> None:
    base_url = validate_endpoint(endpoint)
    code = validate_invite_code(invite_code)
    installation = validate_installation_id(installation_id)
    data = json.dumps(
        {"invite_code": code, "installation_id": installation}, separators=(",", ":")
    ).encode("utf-8")
    request = Request(
        f"{base_url}/revoke",
        data=data,
        headers={"Content-Type": "application/json", "User-Agent": "MPR-Remove-BG-Diagnostics"},
        method="DELETE",
    )
    with urlopen(request, timeout=5) as response:
        response.read(1024)
