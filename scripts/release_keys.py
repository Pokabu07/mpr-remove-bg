"""Rotate the release signing key and protect the private key with Windows DPAPI."""

import argparse
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from white_background_batch.release_security import generate_private_key, public_key_hex  # noqa: E402
from release_key_store import key_store_path, store_private_key  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Rotate the Windows-protected release signing key.")
    parser.add_argument(
        "--rotate",
        action="store_true",
        help="explicitly replace the current signing key and embedded public key",
    )
    args = parser.parse_args()
    if not args.rotate:
        parser.error("Key rotation replaces the trusted publisher key; pass --rotate only when intentionally rotating.")

    private = generate_private_key()
    public = public_key_hex(private)
    source_path = ROOT / "src" / "white_background_batch" / "release_security.py"
    source = source_path.read_text(encoding="utf-8")
    updated, count = re.subn(
        r'(?m)^UPDATE_PUBLIC_KEY_HEX = "[0-9a-f]{64}"$',
        f'UPDATE_PUBLIC_KEY_HEX = "{public}"',
        source,
    )
    if count != 1:
        raise RuntimeError("Could not uniquely locate the embedded release public key.")

    store_path = key_store_path()
    previous_store = store_path.read_bytes() if store_path.exists() else None
    store_private_key(private, store_path)
    temporary = source_path.with_name(source_path.name + ".tmp")
    try:
        temporary.write_text(updated, encoding="utf-8")
        os.replace(temporary, source_path)
    except OSError:
        if previous_store is None:
            store_path.unlink(missing_ok=True)
        else:
            store_path.write_bytes(previous_store)
        temporary.unlink(missing_ok=True)
        raise

    print(f"Publisher public key updated in {source_path}.")
    print(f"Private key stored using Windows DPAPI for this user: {store_path}")
    print("The private key was not displayed. Rebuild the app before packaging a release.")


if __name__ == "__main__":
    main()
