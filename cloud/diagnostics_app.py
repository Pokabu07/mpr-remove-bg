"""Opt-in diagnostics API and private dashboard for MPR Remove BG.

Deploy separately with: python -m modal deploy cloud\\diagnostics_app.py
"""

from __future__ import annotations

import hashlib
import html
import hmac
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import modal
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from white_background_batch.diagnostics import (
    MAX_REPORT_BYTES,
    invite_code_digest,
    sanitize_report,
    validate_installation_id,
    validate_invite_code,
)

APP_NAME = "mpr-remove-bg-diagnostics"
RETENTION_DAYS = 7
MAX_REPORTS_PER_PARTICIPANT_PER_DAY = 100
MAX_TOTAL_REPORTS_PER_DAY = 1000
REPORT_ROOT = Path("/diagnostics")
INVITE_SECRET_NAME = "mpr-remove-bg-diagnostics-invites"
ADMIN_SECRET_NAME = "mpr-remove-bg-diagnostics-admin"

app = modal.App(APP_NAME)
image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("fastapi[standard]")
    .add_local_python_source("white_background_batch")
)
volume = modal.Volume.from_name("mpr-remove-bg-diagnostics", create_if_missing=True, version=2)
basic_auth = HTTPBasic()
logger = logging.getLogger("mpr-diagnostics")


def _authorized_invite(code: str) -> bool:
    try:
        digest = invite_code_digest(code)
    except ValueError:
        return False
    configured = os.environ.get("MPR_DIAGNOSTICS_CODE_HASHES", "")
    hashes = [value.strip().lower() for value in configured.split(",") if value.strip()]
    return any(hmac.compare_digest(digest, allowed) for allowed in hashes)


def _participant_id(code: str, installation_id: str) -> str:
    return hmac.new(
        code.encode("ascii"),
        installation_id.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()[:16]


def _report_limit_reached(participant_id: str, now: datetime) -> bool:
    cutoff = now - timedelta(days=1)
    participant_recent = 0
    total_recent = 0
    for path in REPORT_ROOT.glob("*/*.json"):
        try:
            timestamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        except OSError:
            continue
        if timestamp < cutoff:
            continue
        total_recent += 1
        participant_recent += path.parent.name == participant_id
        if (
            participant_recent >= MAX_REPORTS_PER_PARTICIPANT_PER_DAY
            or total_recent >= MAX_TOTAL_REPORTS_PER_DAY
        ):
            return True
    return False


async def _read_json_body(request: Request) -> dict[str, object]:
    try:
        content_length = int(request.headers.get("content-length", "0") or "0")
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid content length") from None
    if content_length > MAX_REPORT_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Report too large")
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > MAX_REPORT_BYTES:
            raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Report too large")
        chunks.extend(chunk)
    try:
        payload = json.loads(chunks)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid JSON") from None
    if not isinstance(payload, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid report")
    return payload


def _purge_expired(now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=RETENTION_DAYS)
    changed = False
    for path in REPORT_ROOT.glob("*/*.json"):
        try:
            timestamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        except OSError:
            continue
        if timestamp < cutoff:
            path.unlink(missing_ok=True)
            changed = True
    for directory in REPORT_ROOT.iterdir():
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()
            changed = True
    return changed


def _load_reports() -> list[dict[str, object]]:
    reports = []
    for path in REPORT_ROOT.glob("*/*.json"):
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.exception("Could not read diagnostics report")
            continue
        if isinstance(entry, dict):
            reports.append(entry)
    return sorted(reports, key=lambda report: str(report.get("received_at", "")), reverse=True)


def _dashboard_html(reports: list[dict[str, object]]) -> str:
    rows = []
    for entry in reports:
        report = entry.get("report", {})
        if not isinstance(report, dict):
            continue
        system = report.get("system", {})
        batch = report.get("batch", {})
        update = report.get("update", {})
        if not isinstance(system, dict):
            system = {}
        if not isinstance(batch, dict):
            batch = {}
        if not isinstance(update, dict):
            update = {}
        fields = (
            entry.get("received_at", ""),
            entry.get("participant_id", ""),
            report.get("event", ""),
            report.get("app_version", ""),
            f"{system.get('os', '')} {system.get('os_release', '')} · {system.get('architecture', '')}",
            system.get("cpu_model", ""),
            f"{system.get('ram_gib', '?')} GB · {system.get('logical_processors', '?')} threads",
            f"{batch.get('succeeded', '-')} / {batch.get('failed', '-')}",
            f"{batch.get('duration_seconds', '-')} s",
            update.get("target_version", ""),
            update.get("result", ""),
            update.get("failure_stage", ""),
        )
        cells = "".join(f"<td>{html.escape(str(field))}</td>" for field in fields)
        rows.append(f"<tr>{cells}</tr>")
    body = "".join(rows) or '<tr><td colspan="12">Nog geen diagnoseverslagen.</td></tr>'
    return (
        "<!doctype html><html lang='nl'><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>MPR Remove BG - Diagnostiek</title>"
        "<style>body{font:15px Segoe UI,sans-serif;margin:2rem;color:#222}"
        "h1{font-size:1.5rem}p{color:#555}table{border-collapse:collapse;width:100%;font-size:.9rem}"
        "th,td{border:1px solid #ccc;padding:.55rem;text-align:left}th{background:#eee}"
        "tr:nth-child(even){background:#f8f8f8}</style>"
        "<h1>MPR Remove BG · opt-in diagnostiek</h1>"
        f"<p>{len(rows)} verslagen. Gegevens worden na {RETENTION_DAYS} dagen automatisch verwijderd. "
        "Installaties zijn herkenbaar aan een pseudonieme ID. Dit toont alleen beperkte systeemstatistieken, "
        "batchaantallen en update-resultaten; geen foto's, namen, paden of lokale logregels.</p>"
        "<table><thead><tr><th>Ontvangen (UTC)</th><th>Deelnemer</th><th>Gebeurtenis</th>"
        "<th>Versie</th><th>Systeem</th><th>CPU</th><th>RAM / CPU-threads</th>"
        "<th>Geslaagd / mislukt</th><th>Duur</th><th>Update naar</th><th>Update-resultaat</th>"
        "<th>Faalfase</th></tr></thead>"
        f"<tbody>{body}</tbody></table></html>"
    )


def create_diagnostics_api() -> FastAPI:
    web_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @web_app.post("/ingest")
    async def ingest(request: Request):
        payload = await _read_json_body(request)
        if not isinstance(payload, dict) or set(payload) != {"invite_code", "installation_id", "report"}:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid report")
        try:
            code = validate_invite_code(payload["invite_code"])
            installation_id = validate_installation_id(payload["installation_id"])
        except (TypeError, ValueError):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid invite code") from None
        if not _authorized_invite(code):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid invite code")
        try:
            report = sanitize_report(payload["report"])
        except (TypeError, ValueError):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid report") from None

        volume.reload()
        _purge_expired()
        received_at = datetime.now(timezone.utc)
        participant_id = _participant_id(code, installation_id)
        if _report_limit_reached(participant_id, received_at):
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Daily report limit reached")
        directory = REPORT_ROOT / participant_id
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{received_at:%Y%m%dT%H%M%S}-{uuid4().hex}.json"
        record = {
            "received_at": received_at.isoformat(),
            "participant_id": participant_id,
            "report": report,
        }
        path.write_text(json.dumps(record, separators=(",", ":")), encoding="utf-8")
        volume.commit()
        return {"accepted": True}

    @web_app.delete("/revoke")
    async def revoke(request: Request):
        payload = await _read_json_body(request)
        if not isinstance(payload, dict) or set(payload) != {"invite_code", "installation_id"}:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid request")
        try:
            code = validate_invite_code(payload["invite_code"])
            installation_id = validate_installation_id(payload["installation_id"])
        except (TypeError, ValueError):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid invite code") from None
        if not _authorized_invite(code):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid invite code")

        volume.reload()
        participant_dir = REPORT_ROOT / _participant_id(code, installation_id)
        removed = False
        if participant_dir.exists():
            for path in participant_dir.glob("*.json"):
                path.unlink()
                removed = True
            participant_dir.rmdir()
        if removed:
            volume.commit()
        return {"deleted": removed}

    @web_app.get("/dashboard", response_class=HTMLResponse)
    async def dashboard(credentials: HTTPBasicCredentials = Depends(basic_auth)):
        expected = os.environ.get("MPR_DIAGNOSTICS_ADMIN_TOKEN", "")
        expected_username = os.environ.get("MPR_DIAGNOSTICS_ADMIN_USERNAME", "Danny")
        authenticated = (
            bool(expected_username)
            and hmac.compare_digest(credentials.username, expected_username)
            and bool(expected)
            and hmac.compare_digest(credentials.password, expected)
        )
        if not authenticated:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect credentials",
                headers={"WWW-Authenticate": 'Basic realm="MPR diagnostics"'},
            )
        volume.reload()
        if _purge_expired():
            volume.commit()
        reports = _load_reports()
        return HTMLResponse(_dashboard_html(reports))

    return web_app


@app.function(
    image=image,
    secrets=[
        modal.Secret.from_name(INVITE_SECRET_NAME),
        modal.Secret.from_name(ADMIN_SECRET_NAME),
    ],
    volumes={"/diagnostics": volume},
    max_containers=1,
)
@modal.asgi_app()
def diagnostics_api() -> FastAPI:
    return create_diagnostics_api()


@app.function(
    schedule=modal.Period(hours=1),
    image=image,
    volumes={"/diagnostics": volume},
    max_containers=1,
)
def remove_expired_reports() -> None:
    volume.reload()
    if _purge_expired():
        volume.commit()
