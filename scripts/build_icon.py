from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer


ROOT = Path(__file__).resolve().parents[1]
SVG_PATH = ROOT / "src" / "white_background_batch" / "assets" / "mpr_icon.svg"
ICO_PATH = ROOT / "src" / "white_background_batch" / "assets" / "mpr_icon.ico"


renderer = QSvgRenderer(str(SVG_PATH))
if not renderer.isValid():
    raise RuntimeError(f"Could not load icon SVG: {SVG_PATH}")

with TemporaryDirectory() as temporary_directory:
    preview_path = Path(temporary_directory) / "mpr_icon.png"
    image = QImage(256, 256, QImage.Format.Format_RGBA8888)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    if not image.save(str(preview_path)):
        raise RuntimeError("Could not render icon preview")

    with Image.open(preview_path) as icon:
        icon.save(ICO_PATH, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])