"""Authenticated release metadata and safe archive handling.

Release hashes provide integrity only. An Ed25519 signature authenticates the publisher.
The private key must never be installed with, or accessible to, the application.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

# Generated with scripts/release_keys.py. This is a public key: it is safe to embed in the executable.
# The matching private key lives only on the release machine (MPR_RELEASE_PRIVATE_KEY).
UPDATE_PUBLIC_KEY_HEX = "e1896a3b7448358575a500ae337345e9a1ef7188b9eb31cdda5f23c341121c24"
_MANIFEST_NAME = "manifest.json"
_SIGNATURE_NAME = "manifest.json.sig"
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){1,3}(?:[A-Za-z0-9.+-]*)\Z")


class ReleaseSecurityError(ValueError):
    """A release is unsigned, malformed, or not from the trusted publisher."""


def canonical_manifest(manifest: dict) -> bytes:
    """Serialize the exact bytes signed by the release pipeline."""
    return json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def generate_private_key() -> bytes:
    key = Ed25519PrivateKey.generate()
    return base64.b64encode(key.private_bytes_raw()).decode("ascii")


def public_key_hex(private_key_base64: str) -> str:
    try:
        private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(private_key_base64, validate=True))
    except (ValueError, TypeError) as error:
        raise ReleaseSecurityError("Ongeldige private release sleutel.") from error
    return private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()


def sign_manifest(manifest: dict, private_key_base64: str) -> bytes:
    try:
        key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(private_key_base64, validate=True))
    except (ValueError, TypeError) as error:
        raise ReleaseSecurityError("Ongeldige private release sleutel.") from error
    validate_manifest(manifest)
    return key.sign(canonical_manifest(manifest))


def verify_manifest(manifest_bytes: bytes, signature: bytes, public_hex: str | None = None) -> dict:
    """Authenticate and validate metadata before using any path or hash."""
    if len(manifest_bytes) > 1_000_000:
        raise ReleaseSecurityError("Het releasemanifest is te groot.")
    try:
        manifest = json.loads(manifest_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ReleaseSecurityError("Het releasemanifest is ongeldig.") from error
    validate_manifest(manifest)
    trusted_hex = UPDATE_PUBLIC_KEY_HEX if public_hex is None else public_hex
    if not trusted_hex:
        if _allow_unsigned_development_updates():
            return manifest
        raise ReleaseSecurityError(
            "Er is geen vertrouwde updatesleutel geconfigureerd. Installeer een geverifieerde release van de officiële leverancier."
        )
    try:
        public = Ed25519PublicKey.from_public_bytes(bytes.fromhex(trusted_hex))
        public.verify(signature, canonical_manifest(manifest))
    except (ValueError, InvalidSignature) as error:
        raise ReleaseSecurityError("De releasehandtekening is ongeldig. De update is niet geïnstalleerd.") from error
    return manifest


def _allow_unsigned_development_updates() -> bool:
    return not getattr(sys, "frozen", False) and os.environ.get("MPR_ALLOW_UNSIGNED_UPDATES") == "1"


def validate_manifest(manifest: object) -> None:
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"format", "version", "files"}
        or manifest.get("format") != 1
        or not isinstance(manifest.get("version"), str)
        or not _VERSION.fullmatch(manifest["version"])
        or not isinstance(manifest.get("files"), dict)
        or not manifest["files"]
        or len(manifest["files"]) > 20_000
    ):
        raise ReleaseSecurityError("Het releasemanifest heeft een ongeldig formaat.")
    for name, digest in manifest["files"].items():
        if not isinstance(digest, str) or not _HASH.fullmatch(digest):
            raise ReleaseSecurityError("Ongeldige controlesom in het releasemanifest.")
        safe_archive_name(name)


def safe_archive_name(name: object) -> str:
    """Allow only relative POSIX archive paths; no drives, traversal, or links."""
    if not isinstance(name, str) or not name or len(name) > 512 or "\\" in name or "\x00" in name:
        raise ReleaseSecurityError("Ongeldig bestandspad in de release.")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts) or ":" in path.parts[0]:
        raise ReleaseSecurityError("Onveilig bestandspad in de release.")
    if path.parts[0] in {"payload", ".mpr-backup", ".mpr-install"}:
        raise ReleaseSecurityError("Gereserveerd bestandspad in de release.")
    return path.as_posix()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
