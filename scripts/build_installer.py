import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "src" / "white_background_batch" / "assets"
WORK = ROOT / ".pyinstaller-build" / "installer"


def read_version() -> str:
    text = (ROOT / "src" / "white_background_batch" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if match is None:
        raise RuntimeError("__version__ not found in the package")
    return match.group(1)


def build(app_dir: Path, dist_dir: Path) -> Path:
    WORK.mkdir(parents=True, exist_ok=True)
    payload = WORK / "payload.zip"
    version_file = WORK / "version.txt"
    version_file.write_text(read_version(), encoding="utf-8")
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(app_dir.rglob("*")):
            if file.is_file():
                archive.write(file, file.relative_to(app_dir))

    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller",
            "--noconfirm",
            "--onefile",
            "--windowed",
            "--uac-admin",
            "--name", "MPR Remove BG Installer",
            "--icon", str(ASSETS / "mpr_icon.ico"),
            "--add-data", f"{payload};payload",
            "--add-data", f"{version_file};payload",
            "--add-data", f"{ASSETS / 'mpr_logo.png'};assets",
            "--add-data", f"{ASSETS / 'mpr_icon.ico'};assets",
            "--distpath", str(dist_dir),
            "--workpath", str(WORK / "pyinstaller"),
            "--specpath", str(WORK),
            str(ROOT / "installer" / "mpr_installer.py"),
        ],
        check=True,
    )
    return dist_dir / "MPR Remove BG Installer.exe"


if __name__ == "__main__":
    print(build(Path(sys.argv[1]), Path(sys.argv[2])))
