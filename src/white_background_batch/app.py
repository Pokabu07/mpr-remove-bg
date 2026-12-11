import ctypes
import importlib.util
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from hashlib import sha256
from pathlib import Path
from PIL import Image, ImageOps
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSettings, QSignalBlocker, QSize, QUrl, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QColor, QCursor, QDesktopServices, QDragEnterEvent, QDropEvent, QFont, QIcon, QImage, QImageReader, QKeySequence, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen, QPixmap, QPalette, QResizeEvent, QShortcut, QShowEvent, QWheelEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSplitter,
    QSplitterHandle,
    QStackedWidget,
    QStyle,
    QStyleOptionSlider,
    QVBoxLayout,
    QWidget,
)

from .pong import PongDialog
from .processing import prepare_output_directory, save_cutout
from .restore import RestoreEditor, load_source_rgba
from . import __version__
from .updater import UpdateChecker, UpdateDownloader, UpdateInfo, install_and_restart, mark_update_healthy
from .app_log import log, setup_logging, support_log_text
from .cloud import LegacyRunwareKeyCleanupError, load_runware_api_key, remove_runware_api_key, save_runware_api_key
from .worker import (
    BatchWorker,
    ModelLoadWorker,
    RunwareSdkLoadWorker,
    RunwareStatusWorker,
    local_only_ram_gib,
    model_loaded,
    release_model,
    total_memory_gib,
    use_low_memory_mode,
)
from .processor import BLACK, DEFAULT_SHADOW_CUTOFF, WHITE
from .runware_models import get_all_models, get_model_names
from .user_preferences import get_runware_model, set_runware_model


SUPPORTED_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
MAX_BATCH_SIZE = 100
CLOUD_WARM_UP_INTERVAL_SECONDS = 20
RUNWARE_OFFLINE_FAILURE_THRESHOLD = 3
RECOMMENDED_JPEG_QUALITY = 92
BACKGROUND_KEYS = {WHITE: "white", BLACK: "black", None: "transparent"}
LITE_ENGINE_LABELS = ("Lokaal", "Runware")
# The three most recent releases, newest first. Update this with every release.
RECENT_UPDATES = (
    ("1.3.7", (
        "Lite-modus toont de uitvoermap en laat je die direct wijzigen.",
        "EXIF-draaien is optioneel; het opslaan wordt gecontroleerd en mislukkingen worden duidelijk gemeld.",
        "Runware blijft groen totdat drie controles achter elkaar mislukken; mislukte updates bieden de ZIP-download aan.",
        "De Lite-weergave en modelnaam zijn bijgewerkt; de Modal-keuze is tijdelijk verborgen.",
    )),
    ("1.3.6", (
        "In Lite-modus kun je een geselecteerde foto verwijderen of de volledige wachtrij wissen.",
    )),
    ("1.3.5", (
        "De lokale achtergrondmodel wordt pas geladen wanneer je Lokaal kiest of een lokale batch start.",
        "Het venster verschijnt vóór achtergrondtaken starten; de Runware-SDK wordt op lage prioriteit geladen.",
        "Dubbele afbeeldingen worden vóór verwerking uit de wachtrij verwijderd.",
        "Runware verwerkt maximaal vijf afbeeldingen tegelijk.",
    )),

    ("1.3.3", (
        "Bij het starten verschijnt nu een melding als er een update beschikbaar is.",
        "Als een kleine patch niet beschikbaar is, wordt de volledige update automatisch geïnstalleerd en start de app opnieuw.",
        "Het versienummer toont nu de bijgewerkte lijst met de laatste drie releases.",
    )),
)


def _app_settings() -> QSettings:
    return QSettings("MPR", "MPR Remove BG")


THEME_MODES = {
    "dark": {"label": "Donker", "background": "#101010", "panel": "#191919", "panel_alt": "#121212", "text": "#ededed", "muted": "#a0a0a0", "border": "#383838", "list_selected": "transparent", "primary": "#c8102e", "primary_hover": "#e01938", "preview": "#35171c"},
    "slightly-darker": {"label": "Iets donkerder", "background": "#1a1a1a", "panel": "#232323", "panel_alt": "#1d1d1d", "text": "#f0f0f0", "muted": "#b0b0b0", "border": "#4a4a4a", "list_selected": "transparent", "primary": "#c8102e", "primary_hover": "#e01938", "preview": "#43181d"},
    "light": {"label": "Licht", "background": "#f3f3f3", "panel": "#ffffff", "panel_alt": "#f9f9f9", "text": "#1f1f1f", "muted": "#5d5d5d", "border": "#d8d8d8", "list_selected": "transparent", "primary": "#c8102e", "primary_hover": "#e01938", "preview": "#f5dfe3"},
}


def _decoded_image_digest(path: Path, auto_orient: bool = False) -> bytes:
    digest = sha256()
    with Image.open(path) as opened_image:
        source = ImageOps.exif_transpose(opened_image) if auto_orient else opened_image
        image = source.convert("RGBA")

    try:
        digest.update(image.width.to_bytes(8, "big"))
        digest.update(image.height.to_bytes(8, "big"))
        for top in range(0, image.height, 64):
            strip = image.crop((0, top, image.width, min(top + 64, image.height)))
            try:
                digest.update(strip.tobytes())
            finally:
                strip.close()
    finally:
        image.close()
    return digest.digest()


class _SplitterHandle(QSplitterHandle):
    def __init__(self, orientation: Qt.Orientation, parent: QSplitter) -> None:
        super().__init__(orientation, parent)
        self.background_color = QColor()
        self.grip_color = QColor()

    def set_colors(self, background: str, grip: str) -> None:
        self.background_color = QColor(background)
        self.grip_color = QColor(grip)
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.background_color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.grip_color)
        for x in (self.width() // 2 - 3, self.width() // 2 + 1):
            painter.drawRect(x, self.height() // 2 - 8, 2, 16)
        painter.end()


class _Splitter(QSplitter):
    def createHandle(self) -> QSplitterHandle:
        return _SplitterHandle(self.orientation(), self)

    def set_theme_colors(self, background: str, grip: str) -> None:
        for handle in self.findChildren(_SplitterHandle):
            handle.set_colors(background, grip)


class _SegmentButton(QPushButton):
    def __init__(self, label: str) -> None:
        super().__init__(label)
        self.crossed = False

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if not self.crossed:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#c8102e"), 2))
        rect = self.rect().adjusted(6, 6, -6, -6)
        painter.drawLine(rect.topLeft(), rect.bottomRight())
        painter.drawLine(rect.topRight(), rect.bottomLeft())
        painter.end()


class _SegmentedControl(QFrame):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("segmented")
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(3, 3, 3, 3)
        self._layout.setSpacing(2)
        self._group = QButtonGroup(self)
        self._items: list[tuple[_SegmentButton, object]] = []

    def addItem(self, label: str, data: object) -> None:
        button = _SegmentButton(label)
        button.setObjectName("segment")
        button.setCheckable(True)
        button.toggled.connect(self._on_toggled)
        self._group.addButton(button)
        self._layout.addWidget(button)
        self._items.append((button, data))
        if len(self._items) == 1:
            button.setChecked(True)

    def setItemUnavailable(self, data: object, unavailable: bool) -> None:
        for button, value in self._items:
            if value == data:
                button.setEnabled(not unavailable)
                button.crossed = unavailable
                button.update()

    def currentData(self) -> object:
        return next((data for button, data in self._items if button.isChecked()), None)

    def setCurrentData(self, data: object) -> None:
        for button, value in self._items:
            if value == data:
                button.setChecked(True)

    def _on_toggled(self, checked: bool) -> None:
        if checked:
            self.changed.emit()


class _ClickableLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class _DragHeader(QWidget):
    """Header of the frameless lite window: dragging it moves the window."""

    def mousePressEvent(self, event: QMouseEvent) -> None:
        handle = self.window().windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle is not None:
            handle.startSystemMove()
        super().mousePressEvent(event)


class _QualitySlider(QSlider):
    def __init__(self, marker: int) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.marker = marker
        self.setFixedHeight(26)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        option = QStyleOptionSlider()
        self.initStyleOption(option)
        style = self.style()
        groove = style.subControlRect(QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderGroove, self)
        handle = style.subControlRect(QStyle.ComplexControl.CC_Slider, option, QStyle.SubControl.SC_SliderHandle, self)
        offset = style.sliderPositionFromValue(self.minimum(), self.maximum(), self.marker, groove.width() - handle.width())
        x = groove.left() + offset + handle.width() // 2
        painter = QPainter(self)
        painter.setPen(QPen(self.palette().color(QPalette.ColorRole.WindowText), 3))
        painter.drawLine(x, self.rect().top() + 1, x, self.rect().bottom() - 1)
        inside_handle = QPainterPath()
        inside_handle.addEllipse(QRectF(handle))
        painter.setClipPath(inside_handle)
        painter.setPen(QPen(QColor("#000000"), 3))
        painter.drawLine(x, self.rect().top() + 1, x, self.rect().bottom() - 1)
        painter.end()


class _ResizeScroll(QScrollArea):
    resized = Signal()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.resized.emit()


class _RestoreLabel(QLabel):
    stroke_point = Signal(float, float, bool, bool)
    stroke_finished = Signal()
    zoom_requested = Signal(int)
    pan_requested = Signal(int, int)

    def __init__(self, text: str = "Geen voorbeeld") -> None:
        super().__init__(text)
        self._stroking = False
        self._panning = Qt.MouseButton.NoButton
        self._pan_last = QPointF()
        self.brush_enabled = False
        self.erase_mode = False
        self.brush_radius = 0.0
        self._hover: QPointF | None = None
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def set_brush_enabled(self, enabled: bool, erase: bool = False) -> None:
        self.brush_enabled = enabled
        self.erase_mode = erase
        self._hover = None
        self._update_cursor()
        self.update()

    def set_brush_radius(self, radius: float) -> None:
        self.brush_radius = radius
        self.update()

    def _update_cursor(self) -> None:
        if not self.brush_enabled:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        elif self._hover is not None:
            self.setCursor(Qt.CursorShape.BlankCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def _set_hover(self, position: QPointF) -> None:
        inside = self._image_point(position, clamp=False) is not None
        self._hover = position if inside else None
        self._update_cursor()
        self.update()

    def cursor_position(self) -> QPointF:
        return QPointF(self.mapFromGlobal(QCursor.pos()))

    def refresh_hover(self) -> None:
        # The image moves under a stationary mouse when zooming or scrolling, so re-read the real cursor position.
        if self.brush_enabled and self.underMouse():
            self._set_hover(self.cursor_position())

    def anchor_point(self) -> tuple[float, float] | None:
        """Fractional image point under the mouse, or None when the mouse is not over the label."""
        if not self.underMouse():
            return None
        return self._image_point(self.cursor_position(), clamp=True)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        pixmap = self.pixmap()
        if not self.brush_enabled or self._hover is None or pixmap is None or pixmap.isNull():
            return
        # Use the live cursor position: after zoom/scroll the label moves under a still mouse.
        center = self.cursor_position() if self.underMouse() else self._hover
        radius = max(2.0, self.brush_radius * pixmap.width())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(0, 0, 0, 170), 2))
        painter.drawEllipse(center, radius, radius)
        painter.setPen(QPen(QColor(255, 255, 255, 230), 1))
        painter.drawEllipse(center, radius, radius)
        painter.end()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(0, self.refresh_hover)

    def leaveEvent(self, event: QEvent) -> None:
        self._hover = None
        self._update_cursor()
        self.update()
        super().leaveEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta:
            self.zoom_requested.emit(1 if delta > 0 else -1)
            event.accept()
            return
        super().wheelEvent(event)

    def _image_point(self, position: QPointF, clamp: bool) -> tuple[float, float] | None:
        pixmap = self.pixmap()
        if pixmap is None or pixmap.isNull():
            return None
        area = self.contentsRect()
        left = area.x() + (area.width() - pixmap.width()) / 2
        top = area.y() + (area.height() - pixmap.height()) / 2
        x = (position.x() - left) / pixmap.width()
        y = (position.y() - top) / pixmap.height()
        if clamp:
            return min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)
        if 0.0 <= x <= 1.0 and 0.0 <= y <= 1.0:
            return x, y
        return None

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._can_pan(event.button()):
            self._panning = event.button()
            self._pan_last = event.globalPosition()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if self.brush_enabled and event.button() == Qt.MouseButton.LeftButton:
            point = self._image_point(event.position(), clamp=False)
            if point is not None:
                self._stroking = True
                self.stroke_point.emit(point[0], point[1], True, self.erase_mode)
            event.accept()
            return
        super().mousePressEvent(event)

    def _can_pan(self, button: Qt.MouseButton) -> bool:
        if button == Qt.MouseButton.MiddleButton:
            return True
        pixmap = self.pixmap()
        return button == Qt.MouseButton.LeftButton and not self.brush_enabled and pixmap is not None and not pixmap.isNull()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._panning:
            current = event.globalPosition()
            delta = self._pan_last - current
            self._pan_last = current
            self.pan_requested.emit(round(delta.x()), round(delta.y()))
            event.accept()
            return
        if self.brush_enabled:
            self._set_hover(event.position())
        if self._stroking:
            point = self._image_point(event.position(), clamp=True)
            if point is not None:
                self.stroke_point.emit(point[0], point[1], False, self.erase_mode)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._panning and event.button() == self._panning:
            self._panning = Qt.MouseButton.NoButton
            self._update_cursor()
            event.accept()
            return
        if self._stroking and event.button() == Qt.MouseButton.LeftButton:
            self._stroking = False
            self.stroke_finished.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"MPR Remove BG {__version__}")
        self.setAcceptDrops(True)
        self.worker: BatchWorker | None = None
        self.model_loader: ModelLoadWorker | None = None
        self.runware_loader: RunwareSdkLoadWorker | None = None
        self.update_checker: UpdateChecker | None = None
        self.update_downloader: UpdateDownloader | None = None
        self._update_info: UpdateInfo | None = None
        self._editor: RestoreEditor | None = None
        self._editor_source: Path | None = None
        self._zoom = 100
        self._cutout_dir = Path(tempfile.mkdtemp(prefix="mpr-cutouts-"))
        self._busy = False
        self._last_cloud_warm_up = float("-inf")
        self._batch_output_dir: Path | None = None
        self._runware_status_worker: RunwareStatusWorker | None = None
        self._runware_status_online = True
        self._runware_status_failures = 0
        self._runware_status_error: str | None = None
        self._runware_status_monitor_started = False
        self.theme_name = "dark"
        self._settings = _app_settings()
        self._restoring_settings = True
        
        # Find assets folder (works in both dev and PyInstaller builds)
        icon_path = Path(__file__).parent / "assets" / "mpr_icon.ico"
        if not icon_path.exists():
            # Try _internal/assets folder (PyInstaller onedir structure)
            icon_path = Path(sys.executable).parent / "_internal" / "assets" / "mpr_icon.ico"
        if not icon_path.exists():
            # Try alternative path
            icon_path = Path(sys.executable).parent / "assets" / "mpr_icon.ico"
        
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
            log.info(f"Icon loaded from: {icon_path}")
        else:
            log.warning(f"Icon not found at: {icon_path}")
        
        self._build_ui()
        self._restore_settings()
        self._fitted = False
        self.setMinimumSize(QSize(857, 480))
        self._runware_status_poll_timer = QTimer(self)
        self._runware_status_poll_timer.setInterval(30_000)
        self._runware_status_poll_timer.timeout.connect(self._check_runware_status)

    def _restore_settings(self) -> None:
        # The cloud choice is deliberately not remembered: it must be switched on again every time.
        settings = self._settings
        for key in (
            "privacy/diagnostics_enabled",
            "privacy/diagnostics_endpoint",
            "privacy/diagnostics_code",
            "privacy/diagnostics_installation_id",
            "privacy/diagnostics_consent_version",
            "privacy/pending_update_version",
            "privacy/pending_update_result",
            "privacy/pending_update_failure_stage",
            "privacy/pending_update_id",
        ):
            settings.remove(key)
        settings.sync()
        try:
            output_dir = settings.value("options/output_dir", "", type=str)
            if output_dir.strip():
                self.output_path.setText(output_dir)
            background = settings.value("options/background", "", type=str)
            for color, name in BACKGROUND_KEYS.items():
                if name == background:
                    self.background_choice.setCurrentData(color)
            image_format = settings.value("options/format", "", type=str)
            if image_format in {"JPEG", "PNG"}:
                self.format_choice.setCurrentData(image_format)
            self.auto_crop_choice.setChecked(settings.value("options/auto_crop", False, type=bool))
            self.auto_orient_choice.setChecked(settings.value("options/auto_orient", False, type=bool))
            quality = settings.value("options/jpeg_quality", RECOMMENDED_JPEG_QUALITY, type=int)
            self.quality_slider.setValue(max(0, min(100, quality)))
            theme = settings.value("options/theme", "", type=str)
            if theme in THEME_MODES:
                self.apply_theme(theme)
        finally:
            self._restoring_settings = False
        self.background_choice.changed.connect(self._save_settings)
        self.format_choice.changed.connect(self._save_settings)
        self.auto_crop_choice.toggled.connect(self._save_settings)
        self.auto_orient_choice.toggled.connect(self._save_settings)
        self.auto_orient_choice.toggled.connect(self._on_orientation_toggled)
        self.quality_slider.valueChanged.connect(self._save_settings)
        self.output_path.textChanged.connect(self._save_settings)

    def _save_settings(self) -> None:
        if self._restoring_settings:
            return
        settings = self._settings
        settings.setValue("options/output_dir", self.output_path.text())
        settings.setValue("options/background", BACKGROUND_KEYS.get(self.background_choice.currentData(), "white"))
        settings.setValue("options/format", self.format_choice.currentData())
        settings.setValue("options/auto_crop", self.auto_crop_choice.isChecked())
        settings.setValue("options/auto_orient", self.auto_orient_choice.isChecked())
        settings.setValue("options/jpeg_quality", self.quality_slider.value())
        settings.setValue("options/theme", self.theme_name)
        settings.sync()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._fitted:
            self._fitted = True
            self._fit_to_screen()

    def _fit_to_screen(self) -> None:
        content = self._content.minimumSizeHint()
        available = self.screen().availableGeometry()
        full_height = content.height() + 5
        fits = full_height + 40 <= available.height()
        self.setMinimumSize(QSize(content.width(), full_height if fits else 480))
        if fits:
            self.resize(QSize(content.width(), full_height))
            geometry = self.frameGeometry()
            geometry.moveCenter(available.center())
            self.move(geometry.topLeft())
        else:
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)

    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(26, 22, 26, 22)
        root.setSpacing(16)

        header = QHBoxLayout()
        header.setSpacing(14)
        self.brand = _ClickableLabel()
        self.brand.setCursor(Qt.CursorShape.PointingHandCursor)
        self.brand.clicked.connect(self.start_pong)
        header.addWidget(self.brand)
        title_block = QVBoxLayout()
        title_block.setSpacing(6)
        title = QLabel("MPR Remove BG")
        title.setObjectName("title")
        subtitle = QLabel("Achtergrond verwijderen uit productfoto's")
        subtitle.setObjectName("muted")
        title_block.addWidget(title)
        title_block.addWidget(subtitle)
        title_block.addSpacing(11)
        header.addLayout(title_block)
        header.addStretch(1)
        self._install_theme_switcher_corner()
        header.addWidget(self.theme_switcher)
        self.add_button = QPushButton("Foto's toevoegen")
        self.add_button.setObjectName("primary")
        self.add_button.clicked.connect(self.choose_images)
        header.addWidget(self.add_button)
        self.lite_button = QPushButton("Lite modus")
        self.lite_button.setToolTip("Schakel over naar de eenvoudige weergave.")
        self.lite_button.clicked.connect(lambda: self.set_lite_mode(True))
        header.addWidget(self.lite_button)
        root.addLayout(header)
        self._full_root = root

        splitter = _Splitter(Qt.Orientation.Horizontal)
        self.splitter = splitter
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(10)
        splitter.setMinimumHeight(360)
        queue_panel = QFrame()
        queue_panel.setObjectName("panel")
        queue_layout = QVBoxLayout(queue_panel)
        queue_layout.setContentsMargins(16, 15, 16, 16)
        queue_heading = QHBoxLayout()
        queue_label = QLabel("Wachtrij")
        queue_label.setObjectName("sectionTitle")
        queue_label.setMinimumHeight(40)
        self.queue_count = QLabel(f"0 / {MAX_BATCH_SIZE}")
        self.queue_count.setObjectName("badge")
        queue_heading.addWidget(queue_label, 0, Qt.AlignmentFlag.AlignVCenter)
        queue_heading.addStretch(1)
        queue_heading.addWidget(self.queue_count, 0, Qt.AlignmentFlag.AlignVCenter)
        queue_layout.addLayout(queue_heading)

        queue_actions = QHBoxLayout()
        queue_actions.setContentsMargins(0, 0, 0, 0)
        queue_actions.setSpacing(8)
        self.remove_button = QPushButton("Selectie verwijderen")
        self.remove_button.setObjectName("queueAction")
        self.remove_button.clicked.connect(self.remove_selected)
        self.clear_button = QPushButton("Wachtrij wissen")
        self.clear_button.setObjectName("queueAction")
        self.clear_button.clicked.connect(self.clear_queue)
        queue_actions.addWidget(self.remove_button)
        queue_actions.addWidget(self.clear_button)
        queue_actions.addStretch(1)
        queue_layout.addLayout(queue_actions)

        self.image_list = QListWidget()
        self.image_list.currentRowChanged.connect(self.update_preview)
        self.image_list.setAccessibleName("Fotowachtrij")
        queue_body = QWidget()
        queue_body_layout = QGridLayout(queue_body)
        queue_body_layout.setContentsMargins(0, 0, 0, 0)
        queue_body_layout.addWidget(self.image_list, 0, 0)
        self.queue_empty = QLabel("Sleep foto's hierheen\nof klik op Foto's toevoegen")
        self.queue_empty.setObjectName("queueEmpty")
        self.queue_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.queue_empty.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        queue_body_layout.addWidget(self.queue_empty, 0, 0, Qt.AlignmentFlag.AlignCenter)
        queue_layout.addWidget(queue_body, 1)
        self.image_list.currentRowChanged.connect(self._update_queue_actions)

        preview_panel = QFrame()
        preview_panel.setObjectName("panel")
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(16, 15, 16, 16)
        preview_heading = QHBoxLayout()
        preview_label = QLabel("Voorbeeld")
        preview_label.setObjectName("sectionTitle")
        preview_label.setMinimumHeight(40)
        self.preview_status = QLabel("Selecteer een foto")
        self.preview_status.setObjectName("muted")
        preview_heading.addWidget(preview_label, 0, Qt.AlignmentFlag.AlignVCenter)
        preview_heading.addStretch(1)
        preview_heading.addWidget(self.preview_status)
        self.save_button = QPushButton("Opslaan")
        self.save_button.setEnabled(False)
        self.save_button.setToolTip("Sla het bewerkte resultaat op in de uitvoermap.")
        self.save_button.clicked.connect(self.save_result)
        preview_heading.addWidget(self.save_button, 0, Qt.AlignmentFlag.AlignVCenter)
        preview_layout.addLayout(preview_heading)

        image_row = QHBoxLayout()
        self.source_preview = self._preview_column("Origineel")
        self.result_preview = self._preview_column("Resultaat", _RestoreLabel, scrollable=True)
        self.result_scroll = self.result_preview[0].findChild(_ResizeScroll)
        self.result_scroll.resized.connect(self._on_result_resized)
        for scrollbar in (self.result_scroll.horizontalScrollBar(), self.result_scroll.verticalScrollBar()):
            scrollbar.valueChanged.connect(lambda _value: self.result_preview[1].refresh_hover())
        image_row.addWidget(self.source_preview[0], 1)
        image_row.addWidget(self.result_preview[0], 1)
        preview_layout.addLayout(image_row, 1)
        self.result_preview[1].stroke_point.connect(self._on_stroke_point)
        self.result_preview[1].stroke_finished.connect(self._on_stroke_finished)
        self.result_preview[1].zoom_requested.connect(self._on_zoom_step)
        self.result_preview[1].pan_requested.connect(self._on_pan)

        brush_row = QHBoxLayout()
        brush_row.setSpacing(10)
        self.brush_button = QPushButton("Herstelkwast")
        self.brush_button.setCheckable(True)
        self.brush_button.setEnabled(False)
        self.brush_button.setToolTip("Schilder over gebieden die te veel zijn weggehaald om ze terug te zetten.")
        self.brush_button.toggled.connect(self._on_brush_toggled)
        self.erase_button = QPushButton("Wisser")
        self.erase_button.setCheckable(True)
        self.erase_button.setEnabled(False)
        self.erase_button.setToolTip("Schilder over ongewenste resten om ze transparant te maken.")
        self.erase_button.toggled.connect(self._on_brush_toggled)
        self.brush_mode_group = QButtonGroup(self)
        self.brush_mode_group.setExclusive(True)
        self.brush_mode_group.addButton(self.brush_button)
        self.brush_mode_group.addButton(self.erase_button)
        brush_size_label = QLabel("Grootte")
        brush_size_label.setObjectName("fieldLabel")
        self.brush_size = QSlider(Qt.Orientation.Horizontal)
        self.brush_size.setRange(1, 40)
        self.brush_size.setValue(8)
        self.brush_size.setEnabled(False)
        self.brush_reset_button = QPushButton("Herstelling wissen")
        self.brush_reset_button.setEnabled(False)
        self.brush_reset_button.clicked.connect(self._reset_restore_brush)
        self.undo_button = QPushButton("Ongedaan maken")
        self.undo_button.setEnabled(False)
        self.undo_button.setToolTip("Maak de laatste penseelstreek ongedaan (Ctrl+Z).")
        self.undo_button.clicked.connect(self._undo_stroke)
        QShortcut(QKeySequence.StandardKey.Undo, self, activated=self._undo_stroke)
        brush_row.addWidget(self.brush_button)
        brush_row.addWidget(self.erase_button)
        brush_row.addWidget(brush_size_label)
        brush_row.addWidget(self.brush_size, 1)
        brush_row.addWidget(self.undo_button)
        brush_row.addWidget(self.brush_reset_button)
        preview_layout.addLayout(brush_row)
        self.brush_size.valueChanged.connect(self._on_brush_size_changed)
        self._on_brush_size_changed(self.brush_size.value())


        splitter.addWidget(queue_panel)
        splitter.addWidget(preview_panel)
        splitter.setSizes([340, 690])
        root.addWidget(splitter, 1)

        settings = QFrame()
        settings.setObjectName("settings")
        settings_layout = QVBoxLayout(settings)
        settings_layout.setContentsMargins(16, 14, 16, 14)
        settings_layout.setSpacing(12)

        output_row = QHBoxLayout()
        output_row.setSpacing(10)
        output_label = QLabel("Opslaan in")
        output_label.setObjectName("fieldLabel")
        output_label.setMinimumWidth(96)
        output_row.addWidget(output_label)
        self.output_path = QLineEdit(str(Path.home() / "Pictures" / "MPR-Remove-Background"))
        output_row.addWidget(self.output_path, 1)
        self.browse_button = QPushButton("Bladeren")
        self.browse_button.clicked.connect(self.choose_output_folder)
        output_row.addWidget(self.browse_button)
        settings_layout.addLayout(output_row)

        options_row = QHBoxLayout()
        options_row.setSpacing(10)
        background_label = QLabel("Achtergrond")
        background_label.setObjectName("fieldLabel")
        background_label.setMinimumWidth(96)
        options_row.addWidget(background_label)
        self.background_choice = _SegmentedControl()
        self.background_choice.addItem("Wit", WHITE)
        self.background_choice.addItem("Zwart", BLACK)
        self.background_choice.addItem("Transparant", None)
        self.background_choice.changed.connect(self.on_background_changed)
        self.background_choice.changed.connect(self._on_editor_settings_changed)
        options_row.addWidget(self.background_choice)
        
        # Model selector
        self.model_label = QLabel("Model")
        self.model_label.setObjectName("fieldLabel")
        options_row.addSpacing(8)
        options_row.addWidget(self.model_label)
        self.model_choice = QComboBox()
        self.model_choice.setToolTip("Rembg (Lokaal): verwerkt op je eigen PC, geen API key nodig.\nBiRefNet General: hogere kwaliteit via Runware, vereist een Runware API key in cloud_token.json.")
        
        # Add models to dropdown
        all_models = get_all_models()
        for model_key, model in all_models.items():
            tooltip_text = f"{model.description}\nQuality: {model.quality}/100, Speed: {model.speed}/100"
            self.model_choice.addItem(model.name, model_key)
            self.model_choice.setItemData(self.model_choice.count() - 1, tooltip_text, Qt.ToolTipRole)
        
        # Set current model
        current_model_key = get_runware_model()
        index = self.model_choice.findData(current_model_key)
        if index >= 0:
            self.model_choice.setCurrentIndex(index)
        self.model_choice.currentIndexChanged.connect(self._on_model_changed)
        self.model_choice.activated.connect(self._on_model_activated)
        options_row.addWidget(self.model_choice)
        
        self.auto_crop_choice = QCheckBox("Bijsnijden")
        self.auto_crop_choice.setToolTip("Snijd lege randen rond het herkende object weg.")
        options_row.addSpacing(8)
        options_row.addWidget(self.auto_crop_choice)
        self.auto_crop_choice.toggled.connect(self._on_editor_settings_changed)
        self.auto_orient_choice = QCheckBox("EXIF draaien")
        self.auto_orient_choice.setToolTip(
            "Draai de foto volgens de EXIF-oriëntatie die in het bestand is opgeslagen. Standaard uit."
        )
        options_row.addSpacing(8)
        options_row.addWidget(self.auto_orient_choice)
        options_row.addStretch(1)
        format_label = QLabel("Formaat")
        format_label.setObjectName("fieldLabel")
        options_row.addWidget(format_label)
        self.format_choice = _SegmentedControl()
        self.format_choice.addItem("JPG", "JPEG")
        self.format_choice.addItem("PNG", "PNG")
        options_row.addWidget(self.format_choice)
        self.process_button = QPushButton("Batch verwerken")
        self.process_button.setObjectName("primary")
        self.process_button.clicked.connect(self.start_batch)
        options_row.addSpacing(8)
        options_row.addWidget(self.process_button)
        settings_layout.addLayout(options_row)

        quality_row = QHBoxLayout()
        quality_row.setSpacing(10)
        quality_label = QLabel("Kwaliteit")
        quality_label.setObjectName("fieldLabel")
        quality_label.setMinimumWidth(96)
        quality_row.addWidget(quality_label)
        self.quality_slider = _QualitySlider(RECOMMENDED_JPEG_QUALITY)
        self.quality_slider.setRange(0, 100)
        self.quality_slider.setValue(RECOMMENDED_JPEG_QUALITY)
        self.quality_slider.valueChanged.connect(self._on_quality_changed)
        quality_row.addWidget(self.quality_slider, 1)
        self.quality_value = QLabel()
        self.quality_value.setObjectName("qualityValue")
        self.quality_value.setMinimumWidth(64)
        self.quality_value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        quality_row.addWidget(self.quality_value)
        self.quality_recommend_button = QPushButton(f"Aanbevolen: {RECOMMENDED_JPEG_QUALITY}%")
        self.quality_recommend_button.setToolTip("Zet de kwaliteit op de aanbevolen waarde")
        self.quality_recommend_button.clicked.connect(lambda: self.quality_slider.setValue(RECOMMENDED_JPEG_QUALITY))
        quality_row.addWidget(self.quality_recommend_button)
        self.cloud_choice = QCheckBox("Cloud (Modal)", central)
        self.cloud_choice.setToolTip(
            "Experimenteel: verwerk de foto's op een Modal-server. Foto's worden dan geüpload. Standaard uit; lokaal blijft privé."
        )
        if local_only_ram_gib() is not None:
            self.cloud_choice.setToolTip("Niet beschikbaar: deze computer heeft genoeg RAM om lokaal te verwerken.")
        self.cloud_choice.toggled.connect(self._on_cloud_toggled)
        self.cloud_choice.hide()
        self.api_key_button = QPushButton("API-sleutels")
        self.api_key_button.setToolTip("Beheer je Runware API-sleutel.")
        self.api_key_button.clicked.connect(self.manage_api_keys)
        quality_row.addSpacing(8)
        quality_row.addWidget(self.api_key_button)
        self.format_choice.changed.connect(self._update_quality_enabled)
        self._on_quality_changed(self.quality_slider.value())
        self._update_quality_enabled()
        settings_layout.addLayout(quality_row)

        root.addWidget(settings)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress.setFormat("%p%")
        progress_policy = self.progress.sizePolicy()
        progress_policy.setRetainSizeWhenHidden(True)
        self.progress.setSizePolicy(progress_policy)
        self.progress.setVisible(False)
        self.status = QLabel("Sleep foto's naar dit venster of klik op Foto's toevoegen.")
        self.status.setObjectName("muted")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.activity = QLabel("")
        self.activity.setObjectName("muted")
        self.activity.setFixedWidth(18)
        self._spinner_frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
        self._spinner_index = 0
        self._activity_timer = QTimer(self)
        self._activity_timer.setInterval(100)
        self._activity_timer.timeout.connect(self._advance_activity)
        status_row = QHBoxLayout()
        status_row.addStretch()
        status_row.addWidget(self.activity)
        status_row.addWidget(self.status)
        self.cost_label = QLabel("")
        self.cost_label.setObjectName("muted")
        self.cost_label.setToolTip("Geschatte Modal-kosten (T4, 1 CPU, 2 GB en 5 minuten warmhouden). Het echte bedrag staat in je Modal-dashboard.")
        self.cost_label.hide()
        self._batch_cost = 0.0
        self._session_cost = 0.0
        status_row.addSpacing(12)
        status_row.addWidget(self.cost_label)
        status_row.addStretch()
        self.runware_status_label = QLabel("Runware: ONLINE")
        self.runware_status_label.setObjectName("muted")
        self.runware_status_label.setStyleSheet("font-weight: 600; color: #22c55e;")
        self.runware_status_label.setToolTip(
            "De status blijft groen totdat drie controles achter elkaar mislukken. "
            "Dit controleert bereikbaarheid, niet je API-sleutel of saldo."
        )
        status_row.addWidget(self.runware_status_label)
        status_row.addSpacing(10)
        self.log_export_label = _ClickableLabel("Logboek exporteren")
        self.log_export_label.setObjectName("muted")
        self.log_export_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.log_export_label.setToolTip("Bekijk, controleer en sla een opgeschoond logboek op om te delen.")
        self.log_export_label.clicked.connect(self.export_support_log)
        status_row.addWidget(self.log_export_label)
        status_row.addSpacing(10)
        self.version_label = _ClickableLabel(f"v{__version__} · Updates")
        self.version_label.setObjectName("muted")
        self.version_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.version_label.setToolTip("Toon de laatste 3 updates.")
        self.version_label.clicked.connect(self.show_recent_updates)
        status_row.addWidget(self.version_label)
        self.update_label = _ClickableLabel("")
        self.update_label.setObjectName("muted")
        self.update_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_label.setStyleSheet("font-weight: 600;")
        self.update_label.hide()
        self._update_blink_timer = QTimer(self)
        self._update_blink_timer.setInterval(40)
        self._update_blink_timer.timeout.connect(self._blink_update_label)
        self._blink_phase = 0.0
        self.update_label.clicked.connect(self.open_update_page)
        status_row.addWidget(self.update_label)
        self._footer = QWidget()
        footer_layout = QVBoxLayout(self._footer)
        footer_layout.setContentsMargins(0, 0, 0, 0)
        footer_layout.addWidget(self.progress)
        footer_layout.addLayout(status_row)
        root.addWidget(self._footer)

        self._content = central
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setAutoFillBackground(False)
        scroll.setWidget(central)
        self._stack = QStackedWidget()
        self._stack.addWidget(scroll)
        self._lite_page = self._build_lite_page()
        self._stack.addWidget(self._lite_page)
        self.setCentralWidget(self._stack)
        self._update_queue_state()
        self.apply_theme(self.theme_name)

    def _install_theme_switcher_corner(self) -> None:
        self.theme_switcher = QWidget()
        self.theme_switcher.setObjectName("themeSwitcher")
        layout = QHBoxLayout(self.theme_switcher)
        layout.setContentsMargins(0, 0, 2, 0)
        layout.setSpacing(7)
        theme_label = QLabel("Thema")
        theme_label.setObjectName("muted")
        layout.addWidget(theme_label)

        self.theme_buttons: dict[str, QPushButton] = {}
        square_colors = {
            "dark": "#000000",
            "slightly-darker": "#808080",
            "light": "#ffffff",
        }
        for name, color in square_colors.items():
            button = QPushButton()
            button.setCheckable(True)
            button.setToolTip(THEME_MODES[name]["label"])
            button.setAccessibleName(f"Thema: {THEME_MODES[name]['label']}")
            button.setFixedSize(22, 22)
            button.setObjectName("themeSquare")
            button.setProperty("swatchColor", color)
            button.clicked.connect(lambda _checked, selected=name: self.apply_theme(selected))
            self.theme_buttons[name] = button
            layout.addWidget(button)

    @staticmethod
    def _centered_glyph_icon(glyph: str, size: int) -> QIcon:
        # Text glyphs sit off-centre in a button; paint the ink bounds in the middle of the pixmap instead.
        pixmap = QPixmap(size * 2, size * 2)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        font = QFont("Segoe UI Symbol")
        font.setPixelSize(size * 2 - 4)
        painter.setFont(font)
        painter.setPen(QColor("#d0d0d6"))
        ink = painter.fontMetrics().tightBoundingRect(glyph)
        painter.drawText(
            (pixmap.width() - ink.width()) // 2 - ink.x(),
            (pixmap.height() - ink.height()) // 2 - ink.y(),
            glyph,
        )
        painter.end()
        return QIcon(pixmap)

    def _build_lite_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("litePage")
        page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 22, 26, 18)
        layout.setSpacing(16)

        header_widget = _DragHeader()
        header = QHBoxLayout(header_widget)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(12)
        self.lite_logo = QLabel()
        self.lite_logo.setObjectName("liteLogo")
        self.lite_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lite_logo.setFixedSize(72, 44)
        header.addWidget(self.lite_logo)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel("MPR Remove BG")
        title.setObjectName("liteTitle")
        titles.addWidget(title)
        header.addLayout(titles)
        header.addStretch(1)
        self.lite_start = QPushButton("Start verwerking")
        self.lite_start.setObjectName("liteStart")
        self.lite_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lite_start.clicked.connect(self.start_batch)
        header.addWidget(self.lite_start)
        full_button = QPushButton()
        full_button.setObjectName("liteGear")
        full_button.setFixedSize(40, 40)
        full_button.setIcon(self._centered_glyph_icon("⚙", 22))
        full_button.setIconSize(QSize(22, 22))
        full_button.setCursor(Qt.CursorShape.PointingHandCursor)
        full_button.setToolTip("Instellingen: schakel terug naar de volledige versie.")
        full_button.clicked.connect(lambda: self.set_lite_mode(False))
        header.addWidget(full_button)
        for text, tip, slot in (("–", "Minimaliseren", self.showMinimized), ("✕", "Sluiten", self.close)):
            window_button = QPushButton(text)
            window_button.setObjectName("liteWindowButton")
            window_button.setFixedSize(30, 30)
            window_button.setToolTip(tip)
            window_button.setCursor(Qt.CursorShape.PointingHandCursor)
            window_button.clicked.connect(slot)
            header.addWidget(window_button)
        layout.addWidget(header_widget)

        lite_queue_toolbar = QWidget()
        lite_queue_toolbar_layout = QHBoxLayout(lite_queue_toolbar)
        lite_queue_toolbar_layout.setContentsMargins(0, 0, 0, 0)
        lite_queue_toolbar_layout.setSpacing(8)

        self.lite_add = QPushButton("+ Foto's toevoegen")
        self.lite_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lite_add.clicked.connect(self.choose_images)
        lite_queue_toolbar_layout.addWidget(self.lite_add)
        lite_queue_toolbar_layout.addStretch(1)

        self.lite_remove_button = QPushButton("Foto verwijderen")
        self.lite_remove_button.setObjectName("liteQueueAction")
        self.lite_remove_button.clicked.connect(self._remove_lite_selected)
        lite_queue_toolbar_layout.addWidget(self.lite_remove_button)
        self.lite_clear_button = QPushButton("Alles verwijderen")
        self.lite_clear_button.setObjectName("liteQueueAction")
        self.lite_clear_button.clicked.connect(self.clear_queue)
        lite_queue_toolbar_layout.addWidget(self.lite_clear_button)

        for button in (self.lite_add, self.lite_remove_button, self.lite_clear_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)

        lite_queue_toolbar.hide()
        self.lite_queue_toolbar = lite_queue_toolbar
        layout.addWidget(lite_queue_toolbar)

        self.lite_drop = _ClickableLabel(
            "<div style='font-size:30pt; color:#ef4444;'>&#8593;</div>"
            "<div style='font-size:14pt; font-weight:700;'>Sleep foto's hierheen</div>"
            "<div style='font-size:9pt;'>of klik om te kiezen · max. 100 foto's</div>"
        )
        self.lite_drop.setObjectName("liteDrop")
        self.lite_drop.setTextFormat(Qt.TextFormat.RichText)
        self.lite_drop.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lite_drop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lite_drop.setMinimumHeight(200)
        self.lite_drop.clicked.connect(self.choose_images)
        layout.addWidget(self.lite_drop, 1)

        self.lite_list = QListWidget()
        self.lite_list.setObjectName("liteList")
        self.lite_list.setViewMode(QListWidget.ViewMode.IconMode)
        self.lite_list.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.lite_list.setMovement(QListWidget.Movement.Static)
        self.lite_list.setIconSize(QSize(96, 96))
        self.lite_list.setGridSize(QSize(120, 138))
        self.lite_list.setWordWrap(True)
        self.lite_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.lite_list.currentRowChanged.connect(self._on_lite_current_row_changed)
        self.lite_list.setAccessibleName("Fotowachtrij (lite)")
        self.lite_list.setMinimumHeight(200)
        self.lite_list.hide()
        layout.addWidget(self.lite_list, 1)
        self._lite_icons: dict[str, QIcon] = {}

        self.lite_count = QLabel()
        self.lite_count.setObjectName("muted")
        self.lite_count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.lite_count)

        output_location = QWidget()
        output_location_layout = QHBoxLayout(output_location)
        output_location_layout.setContentsMargins(0, 0, 0, 0)
        output_location_layout.setSpacing(8)
        output_location_label = QLabel("Opslaan in:")
        output_location_label.setObjectName("fieldLabel")
        self.lite_output_path_label = QLabel()
        self.lite_output_path_label.setObjectName("muted")
        self.lite_output_path_label.setMinimumWidth(0)
        self.lite_output_path_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        self.lite_output_choose_button = QPushButton("Map kiezen")
        self.lite_output_choose_button.clicked.connect(self.choose_output_folder)
        output_location_layout.addWidget(output_location_label)
        output_location_layout.addWidget(self.lite_output_path_label, 1)
        output_location_layout.addWidget(self.lite_output_choose_button)
        layout.addWidget(output_location)
        self.output_path.textChanged.connect(self._update_lite_output_location)
        self._update_lite_output_location()

        engine_frame = QFrame()
        engine_frame.setObjectName("liteEngine")
        engine_row = QHBoxLayout(engine_frame)
        engine_row.setContentsMargins(14, 4, 8, 4)
        engine_row.setSpacing(10)
        engine_label = QLabel("Verwerking:")
        engine_label.setObjectName("fieldLabel")
        self.lite_engine = QComboBox()
        self.lite_engine.setObjectName("liteEngineCombo")
        for label in LITE_ENGINE_LABELS:
            self.lite_engine.addItem(label)
        self.lite_engine.setToolTip(
            "Lokaal: op deze computer, gratis.\nRunware: via de Runware API."
        )
        self.lite_engine.activated.connect(self._on_lite_engine_chosen)
        self.lite_auto_orient_choice = QCheckBox("EXIF draaien")
        self.lite_auto_orient_choice.setToolTip(
            "Pas de camera-oriëntatie uit de EXIF-metadata toe op voorbeelden en uitvoer."
        )
        self.lite_auto_orient_choice.toggled.connect(self.auto_orient_choice.setChecked)
        self.auto_orient_choice.toggled.connect(self.lite_auto_orient_choice.setChecked)
        engine_row.addWidget(engine_label)
        engine_row.addWidget(self.lite_engine, 1)
        engine_row.addWidget(self.lite_auto_orient_choice)
        engine_container = QWidget()
        engine_container_layout = QHBoxLayout(engine_container)
        engine_container_layout.setContentsMargins(32, 24, 32, 26)
        engine_container_layout.setSpacing(0)
        engine_container_layout.addWidget(engine_frame)
        layout.addWidget(engine_container)

        self._lite_root = layout
        # Keep the lite engine dropdown in step with the full view's Cloud and model controls.
        self.cloud_choice.toggled.connect(self._sync_lite_engine)
        self.model_choice.currentIndexChanged.connect(self._sync_lite_engine)
        self._sync_lite_engine()
        return page

    def set_lite_mode(self, lite: bool) -> None:
        self._set_frameless(lite)
        if lite:
            self._full_root.removeWidget(self._footer)
            self._lite_root.addWidget(self._footer)
            self._stack.setCurrentWidget(self._lite_page)
            self.setMinimumSize(self._lite_page.minimumSizeHint())
            if self.isMaximized():
                self.showNormal()
            hint = self._lite_page.sizeHint()
            self.resize(QSize(max(hint.width(), 560), hint.height()))
        else:
            self._lite_root.removeWidget(self._footer)
            self._full_root.addWidget(self._footer)
            self._stack.setCurrentIndex(0)
            self._fit_to_screen()

    def _set_frameless(self, frameless: bool) -> None:
        # The lite view draws its own rounded window instead of the native title bar.
        if bool(self.windowFlags() & Qt.WindowType.FramelessWindowHint) == frameless:
            return
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, frameless)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, frameless)
        if not frameless:
            # Qt leaves this set after translucency is switched off, which paints the window black.
            self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, False)
        self.setProperty("lite", frameless)
        self.style().unpolish(self)
        self.style().polish(self)
        if visible:
            self.show()
            if not frameless:
                self._apply_native_title_bar()

    def _update_lite_output_location(self, _text: str = "") -> None:
        raw_path = self.output_path.text().strip()
        if not raw_path:
            self.lite_output_path_label.setText("Geen uitvoermap ingesteld")
            self.lite_output_path_label.setToolTip("")
            return
        path = Path(raw_path).expanduser()
        self.lite_output_path_label.setText(path.name or str(path))
        self.lite_output_path_label.setToolTip(str(path))

    def _on_lite_engine_chosen(self, index: int) -> None:
        engine = LITE_ENGINE_LABELS[index]
        self.cloud_choice.setChecked(False)
        if engine == "Lokaal":
            local_index = self.model_choice.findData("rembg_local")
            if self.model_choice.currentIndex() == local_index:
                self.preload_model()
            else:
                self.model_choice.setCurrentIndex(local_index)
        elif engine == "Runware" and self.model_choice.currentData() == "rembg_local":
            self.model_choice.setCurrentIndex(1 if self.model_choice.count() > 1 else 0)
        self._sync_lite_engine()

    def _sync_lite_engine(self, *_: object) -> None:
        if self.cloud_choice.isChecked():
            self.lite_engine.setCurrentIndex(-1)
            return
        if self.model_choice.currentData() not in (None, "rembg_local"):
            label = "Runware"
        else:
            label = "Lokaal"
        self.lite_engine.setCurrentIndex(LITE_ENGINE_LABELS.index(label))

    def _update_queue_actions(self, _row: int = -1) -> None:
        has_items = self.image_list.count() > 0
        self.remove_button.setEnabled(has_items and self.image_list.currentRow() >= 0)
        self.clear_button.setEnabled(has_items)

    def _update_queue_state(self) -> None:
        self.queue_empty.setVisible(self.image_list.count() == 0)
        count = self.image_list.count()
        self.lite_count.setText(
            "Geen foto's in de wachtrij" if count == 0 else f"{count} foto('s) in de wachtrij"
        )
        self._update_queue_actions()
        self._refresh_lite_list()
        self._update_lite_queue_actions()

    def _on_lite_current_row_changed(self, row: int) -> None:
        if row != self.image_list.currentRow():
            self.image_list.setCurrentRow(row)
        self._update_lite_queue_actions()

    def _update_lite_queue_actions(self, _row: int = -1) -> None:
        has_items = self.image_list.count() > 0
        self.lite_queue_toolbar.setVisible(has_items)
        self.lite_add.setVisible(has_items)
        self.lite_remove_button.setVisible(has_items)
        self.lite_clear_button.setVisible(has_items)
        self.lite_remove_button.setEnabled(
            not self._busy and 0 <= self.lite_list.currentRow() < self.image_list.count()
        )
        self.lite_clear_button.setEnabled(not self._busy and has_items)

    def _remove_lite_selected(self) -> None:
        row = self.lite_list.currentRow()
        if 0 <= row < self.image_list.count():
            self.image_list.setCurrentRow(row)
            self.remove_selected()

    def _lite_icon(self, path: str, auto_orient: bool = False) -> QIcon:
        try:
            key = f"{path}|{Path(path).stat().st_mtime_ns}|{auto_orient}"
        except OSError:
            return QIcon()
        icon = self._lite_icons.get(key)
        if icon is None:
            reader = QImageReader(path)
            reader.setAutoTransform(auto_orient)
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(192, 192, Qt.AspectRatioMode.KeepAspectRatio))
            icon = QIcon(QPixmap.fromImage(reader.read()))
            self._lite_icons[key] = icon
        return icon

    def _refresh_lite_list(self) -> None:
        count = self.image_list.count()
        has_items = count > 0
        self.lite_drop.setVisible(not has_items)
        self.lite_list.setVisible(has_items)
        self.lite_add.setVisible(has_items)
        paths = [self.image_list.item(row).data(Qt.ItemDataRole.UserRole) for row in range(count)]
        current = [self.lite_list.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.lite_list.count())]
        if paths != current:
            with QSignalBlocker(self.lite_list):
                self.lite_list.clear()
                for path in paths:
                    item = QListWidgetItem("")
                    item.setData(Qt.ItemDataRole.UserRole, path)
                    self.lite_list.addItem(item)
        for row in range(count):
            source = self.image_list.item(row)
            target = self.lite_list.item(row)
            auto_orient = self._orientation_for_item(source)
            output = source.data(Qt.ItemDataRole.UserRole + 1)
            shown = output if output and Path(output).exists() else paths[row]
            if (
                target.data(Qt.ItemDataRole.UserRole + 1) != shown
                or target.data(Qt.ItemDataRole.UserRole + 2) != auto_orient
            ):
                target.setIcon(self._lite_icon(shown, auto_orient))
                target.setData(Qt.ItemDataRole.UserRole + 1, shown)
                target.setData(Qt.ItemDataRole.UserRole + 2, auto_orient)
            status = source.text().split("   ·   ", 1)[-1]
            target.setText(f"{Path(paths[row]).name}\n{status}")
            target.setToolTip(source.toolTip())
            target.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.lite_list.setCurrentRow(self.image_list.currentRow())
        self._update_lite_queue_actions()

    def _orientation_for_item(self, item: QListWidgetItem) -> bool:
        orientation = item.data(Qt.ItemDataRole.UserRole + 3)
        return self.auto_orient_choice.isChecked() if orientation is None else bool(orientation)

    def _on_orientation_toggled(self, _checked: bool) -> None:
        self._lite_icons.clear()
        self._refresh_lite_list()
        self.update_preview(self.image_list.currentRow())

    def preload_model(self) -> None:
        if model_loaded() or (self.model_loader is not None and self.model_loader.isRunning()):
            return
        self.model_loader = ModelLoadWorker()
        self.model_loader.state_changed.connect(self.on_worker_state_changed)
        self.model_loader.model_progress.connect(self.on_model_progress)
        self.model_loader.start()

    def preload_runware_sdk(self) -> None:
        if self.runware_loader is not None:
            return
        self.runware_loader = RunwareSdkLoadWorker()
        self.runware_loader.start(QThread.Priority.LowPriority)

    def start_background_tasks(self) -> None:
        self.preload_runware_sdk()
        self.start_runware_status_monitor()
        self.check_for_updates()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
        self._runware_status_poll_timer.stop()
        workers = [
            worker
            for worker in (
                self.worker,
                self.model_loader,
                self.runware_loader,
                self._runware_status_worker,
                self.update_checker,
                self.update_downloader,
            )
            if worker is not None
        ]
        for worker in workers:
            worker.wait(3000)
        shutil.rmtree(self._cutout_dir, ignore_errors=True)
        super().closeEvent(event)
        if any(worker.isRunning() for worker in workers):
            os._exit(0)

    def start_runware_status_monitor(self) -> None:
        if self._runware_status_monitor_started:
            return
        self._runware_status_monitor_started = True
        self._runware_status_poll_timer.start()
        self._check_runware_status()

    def _check_runware_status(self) -> None:
        if self._runware_status_worker is not None and self._runware_status_worker.isRunning():
            return
        self._runware_status_worker = RunwareStatusWorker()
        self._runware_status_worker.status_ready.connect(self._on_runware_status_ready)
        self._runware_status_worker.start()

    def _on_runware_status_ready(self, online: bool, error: str) -> None:
        if online:
            self._runware_status_online = True
            self._runware_status_failures = 0
            self._runware_status_error = None
        else:
            self._runware_status_failures += 1
            self._runware_status_error = error or None
            if self._runware_status_failures >= RUNWARE_OFFLINE_FAILURE_THRESHOLD:
                self._runware_status_online = False
        self._render_runware_status()

    def _render_runware_status(self) -> None:
        if self._runware_status_online:
            self.runware_status_label.setText("Runware: ONLINE")
            self.runware_status_label.setStyleSheet("font-weight: 600; color: #22c55e;")
            tooltip = (
                "De status blijft groen totdat drie controles achter elkaar mislukken. "
                "Dit controleert bereikbaarheid, niet je API-sleutel of saldo."
            )
            if self._runware_status_failures:
                remaining = RUNWARE_OFFLINE_FAILURE_THRESHOLD - self._runware_status_failures
                tooltip += f"\nMislukte controles: {self._runware_status_failures}; nog {remaining} nodig voor OFFLINE."
                if self._runware_status_error:
                    tooltip += f"\nLaatste fout: {self._runware_status_error}"
            self.runware_status_label.setToolTip(tooltip)
            return
        self.runware_status_label.setText("Runware: OFFLINE")
        self.runware_status_label.setStyleSheet("font-weight: 600; color: #ef4444;")
        self.runware_status_label.setToolTip(
            "De Runware API-server kon niet worden bereikt."
            + (f"\n\n{self._runware_status_error}" if self._runware_status_error else "")
        )

    def _apply_system_palette(self, palette: dict[str, str]) -> None:
        app = QApplication.instance()
        if app is None:
            return

        qpalette = app.palette()
        qpalette.setColor(QPalette.ColorRole.Window, QColor(palette["background"]))
        qpalette.setColor(QPalette.ColorRole.WindowText, QColor(palette["text"]))
        qpalette.setColor(QPalette.ColorRole.Base, QColor(palette["panel_alt"]))
        qpalette.setColor(QPalette.ColorRole.AlternateBase, QColor(palette["panel"]))
        qpalette.setColor(QPalette.ColorRole.ToolTipBase, QColor(palette["panel"]))
        qpalette.setColor(QPalette.ColorRole.ToolTipText, QColor(palette["text"]))
        qpalette.setColor(QPalette.ColorRole.Text, QColor(palette["text"]))
        qpalette.setColor(QPalette.ColorRole.Button, QColor(palette["panel_alt"]))
        qpalette.setColor(QPalette.ColorRole.ButtonText, QColor(palette["text"]))
        qpalette.setColor(QPalette.ColorRole.BrightText, QColor(palette["text"]))
        qpalette.setColor(QPalette.ColorRole.Highlight, QColor(palette["primary"]))
        qpalette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        app.setPalette(qpalette)

    def _apply_native_title_bar(self) -> None:
        if sys.platform != "win32":
            return
        hwnd = int(self.winId())
        palette = THEME_MODES.get(self.theme_name, THEME_MODES["dark"])
        dark = ctypes.c_int(1 if self.theme_name != "light" else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        for attribute, key in ((35, "background"), (36, "text")):
            rgb = QColor(palette[key])
            value = ctypes.c_uint32(rgb.red() | (rgb.green() << 8) | (rgb.blue() << 16))
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))

    def _logo_pixmap(self, name: str) -> QPixmap:
        # Find assets folder (works in both dev and PyInstaller builds)
        logo_path = Path(__file__).parent / "assets" / "mpr_logo.png"
        if not logo_path.exists():
            # Try _internal/assets folder (PyInstaller onedir structure)
            logo_path = Path(sys.executable).parent / "_internal" / "assets" / "mpr_logo.png"
        if not logo_path.exists():
            # Try alternative path
            logo_path = Path(sys.executable).parent / "assets" / "mpr_logo.png"
        
        if not logo_path.exists():
            # Fallback: return empty pixmap
            return QPixmap()
        
        image = QImage(str(logo_path)).convertToFormat(QImage.Format.Format_ARGB32)
        if name == "slightly-darker":
            for y in range(image.height()):
                for x in range(image.width()):
                    color = image.pixelColor(x, y)
                    if color.alpha() and color.red() < 120:
                        image.setPixelColor(x, y, QColor(255, 255, 255, color.alpha()))
        return QPixmap.fromImage(image).scaledToHeight(56, Qt.TransformationMode.SmoothTransformation)

    def apply_theme(self, name: str | None) -> None:
        if name not in THEME_MODES:
            name = "dark"

        self.theme_name = name
        self._save_settings()
        palette = THEME_MODES[name]
        self._muted_color = palette["muted"]
        if hasattr(self, "theme_buttons"):
            for key, button in self.theme_buttons.items():
                button.setChecked(key == name)
                swatch = button.property("swatchColor")
                button.setStyleSheet(
                    f"QPushButton#themeSquare {{ background: {swatch}; border: 1px solid {palette['border']}; border-radius: 6px; padding: 0px; }}"
                    f"QPushButton#themeSquare:hover {{ border: 2px solid {palette['primary_hover']}; }}"
                    f"QPushButton#themeSquare:checked {{ border: 2px solid {palette['primary']}; }}"
                )
        self._apply_system_palette(palette)
        self.splitter.set_theme_colors(palette["background"], palette["primary"])
        logo_pixmap = self._logo_pixmap(name)
        self.brand.setPixmap(logo_pixmap)
        if hasattr(self, "lite_logo"):
            self.lite_logo.setPixmap(
                logo_pixmap.scaledToHeight(36, Qt.TransformationMode.SmoothTransformation)
            )
        self._apply_native_title_bar()

        self.setStyleSheet(
            f"QMainWindow, QWidget {{ background: {palette['background']}; color: {palette['text']}; }}"
            f"QWidget {{ font-family: 'Segoe UI'; font-size: 10pt; background: transparent; }}"
            f"QMainWindow {{ background: {palette['background']}; }}"
            f"QLabel {{ background: transparent; }}"
            f"QLabel#title {{ font-size: 21pt; font-weight: 700; color: {palette['text']}; }}"
            f"QLabel#sectionTitle {{ font-size: 12pt; font-weight: 600; color: {palette['text']}; }}"
            f"QLabel#qualityValue {{ font-size: 11pt; font-weight: 700; color: {palette['primary']}; background: {palette['panel_alt']}; border: 1px solid {palette['border']}; border-radius: 8px; padding: 4px 8px 8px 8px; }}"
            f"QLabel#muted {{ color: {palette['muted']}; }}"
            f"QLabel#fieldLabel {{ color: {palette['muted']}; font-weight: 600; }}"
            f"QLabel#badge {{ color: {palette['muted']}; background: {palette['panel_alt']}; border: 2px solid {palette['border']}; border-radius: 10px; padding: 1px 10px; }}"
            f"QLabel#queueEmpty {{ color: {palette['muted']}; font-size: 11pt; font-weight: 600; background: transparent; }}"
            f"QMainWindow[lite=\"true\"] {{ background: transparent; }}"
            f"QWidget#litePage {{ background: {palette['background']}; border: 1px solid {palette['border']}; border-radius: 18px; }}"
            f"QPushButton#liteWindowButton {{ color: {palette['muted']}; background: transparent; border: 0; border-radius: 15px; padding: 0; font-size: 11pt; }}"
            f"QPushButton#liteWindowButton:hover {{ background: {palette['panel_alt']}; color: {palette['text']}; }}"
            f"QLabel#liteDrop {{ color: {palette['text']}; background: {palette['panel_alt']}; border: 2px dashed {palette['primary']}; border-radius: 16px; padding: 24px; }}"
            f"QLabel#liteTitle {{ font-size: 14pt; font-weight: 700; color: {palette['text']}; }}"
            f"QPushButton#liteStart {{ color: #ffffff; background: {palette['primary']}; border: 0; border-radius: 18px; padding: 10px 22px; font-weight: 700; }}"
            f"QPushButton#liteStart:hover {{ background: {palette['primary_hover']}; }}"
            f"QPushButton#liteStart:disabled {{ background: {palette['panel_alt']}; color: {palette['muted']}; }}"
            f"QPushButton#liteGear {{ font-size: 14pt; padding: 0; border-radius: 20px; }}"
            f"QPushButton#liteQueueAction {{ padding: 7px 10px; font-size: 9pt; }}"
            f"QPushButton#queueAction {{ padding: 7px 10px; font-size: 9pt; }}"
            f"QFrame#liteEngine {{ background: {palette['panel_alt']}; border: 1px solid {palette['primary']}; border-radius: 10px; }}"
            f"QListWidget#liteList {{ background: {palette['panel_alt']}; border: 2px dashed {palette['primary']}; border-radius: 16px; padding: 8px; }}"
            f"QListWidget#liteList::item {{ border: 0; background: transparent; color: {palette['text']}; }}"
            f"QListWidget#liteList::item:selected {{ background: {palette['preview']}; border-radius: 6px; }}"
            f"QComboBox#liteEngineCombo {{ background: transparent; border: 0; font-weight: 700; }}"
            f"QFrame#panel, QFrame#settings {{ background: {palette['panel']}; border: 1px solid {palette['border']}; border-radius: 14px; }}"
            f"QListWidget {{ background: {palette['panel_alt']}; color: {palette['text']}; border: 1px solid {palette['border']}; border-radius: 8px; padding: 4px; selection-background-color: {palette['preview']}; selection-color: {palette['text']}; }}"
            f"QListWidget::item {{ padding: 10px 8px; border-bottom: 1px solid {palette['border']}; border-left: 3px solid transparent; background: transparent; }}"
            f"QListWidget::item:hover {{ background: {palette['panel']}; }}"
            f"QListWidget::item:selected {{ background: {palette['preview']}; color: {palette['text']}; border-left: 3px solid {palette['primary']}; outline: none; }}"
            f"QListWidget::item:focus {{ outline: none; background: transparent; }}"
            f"QLabel#imagePreview {{ background: {palette['background']}; border: 2px solid {palette['border']}; border-radius: 4px; color: {palette['muted']}; }}"
            f"QScrollArea#imagePreview {{ background: {palette['background']}; border: 2px solid {palette['border']}; border-radius: 4px; }}"
            f"QLabel#previewContent {{ background: {palette['background']}; color: {palette['muted']}; }}"
            f"QPushButton {{ color: {palette['text']}; background: {palette['panel_alt']}; border: 1px solid {palette['border']}; border-radius: 8px; padding: 9px 16px; }}"
            f"QPushButton:hover {{ background: {palette['panel']}; border-color: {palette['border']}; }}"
            f"QPushButton:focus, QLineEdit:focus {{ border-color: {palette['primary']}; }}"
            f"QPushButton:pressed {{ background: {palette['background']}; }}"
            f"QPushButton:disabled {{ color: {palette['muted']}; background: {palette['panel_alt']}; border-color: {palette['border']}; }}"
            f"QPushButton#primary {{ color: #ffffff; background: {palette['primary']}; border-color: {palette['primary']}; font-weight: 650; }}"
            f"QPushButton#primary:hover {{ background: {palette['primary_hover']}; border-color: {palette['primary_hover']}; }}"
            f"QPushButton#preview {{ color: {palette['text']}; background: {palette['panel_alt']}; border-color: {palette['border']}; }}"
            f"QPushButton#preview:hover {{ background: {palette['preview']}; }}"
            f"QLineEdit {{ color: {palette['text']}; background: {palette['panel_alt']}; border: 2px solid {palette['border']}; border-radius: 6px; padding: 7px; selection-background-color: {palette['primary']}; }}"
            f"QFrame#segmented {{ background: {palette['panel_alt']}; border: 2px solid {palette['border']}; border-radius: 8px; }}"
            f"QPushButton#segment {{ color: {palette['muted']}; background: transparent; border: 0; border-radius: 6px; padding: 6px 14px; font-weight: 600; }}"
            f"QPushButton#segment:hover {{ color: {palette['text']}; background: {palette['panel']}; }}"
            f"QPushButton#segment:checked {{ color: #ffffff; background: {palette['primary']}; }}"
            f"QCheckBox {{ color: {palette['muted']}; font-weight: 600; spacing: 6px; }}"
            f"QCheckBox::indicator {{ width: 16px; height: 16px; background: {palette['panel_alt']}; border: 2px solid {palette['border']}; border-radius: 3px; }}"
            f"QCheckBox::indicator:checked {{ background: {palette['primary']}; border-color: {palette['primary_hover']}; }}"
            f"QSlider::groove:horizontal {{ height: 6px; background: {palette['border']}; border-radius: 3px; }}"
            f"QSlider::sub-page:horizontal {{ background: {palette['primary']}; border-radius: 3px; }}"
            f"QSlider::handle:horizontal {{ background: {palette['text']}; width: 14px; height: 14px; margin: -4px 0; border-radius: 7px; }}"
            f"QSlider::sub-page:horizontal:disabled {{ background: {palette['muted']}; }}"
            f"QSlider::handle:horizontal:disabled {{ background: {palette['muted']}; }}"
            f"QProgressBar {{ background: {palette['panel_alt']}; border: 0; border-radius: 3px; height: 7px; }}"
            f"QProgressBar::chunk {{ background: {palette['primary']}; border-radius: 3px; }}"
            f"QScrollBar:vertical {{ background: {palette['panel_alt']}; width: 10px; margin: 0; }}"
            f"QScrollBar::handle:vertical {{ background: {palette['border']}; min-height: 24px; border-radius: 4px; }}"
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}"
        )

    @staticmethod
    def _preview_column(title: str, label_class: type[QLabel] = QLabel, scrollable: bool = False) -> tuple[QWidget, QLabel]:
        column = QWidget()
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        caption = QLabel(title)
        caption.setObjectName("muted")
        image = label_class("Geen voorbeeld")
        image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(caption)
        if scrollable:
            image.setObjectName("previewContent")
            scroll = _ResizeScroll()
            scroll.setObjectName("imagePreview")
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setMinimumSize(180, 120)
            scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            scroll.setWidget(image)
            layout.addWidget(scroll, 1)
        else:
            image.setObjectName("imagePreview")
            image.setMinimumSize(180, 120)
            image.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            layout.addWidget(image, 1)
        return column, image

    def start_pong(self) -> None:
        dialog = PongDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def choose_images(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Kies productfoto's",
            str(Path.home()),
            "Afbeeldingen (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)",
        )
        self.add_images([Path(path) for path in paths])

    def add_images(self, paths: list[Path]) -> None:
        existing = {Path(self.image_list.item(row).data(Qt.ItemDataRole.UserRole)) for row in range(self.image_list.count())}
        added = 0
        for path in paths:
            path = path.resolve()
            if path.suffix.lower() not in SUPPORTED_SUFFIXES or path in existing:
                continue
            if self.image_list.count() >= MAX_BATCH_SIZE:
                break
            item = QListWidgetItem(f"{path.name}   ·   Gereed")
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setData(Qt.ItemDataRole.UserRole + 1, "")
            self.image_list.addItem(item)
            existing.add(path)
            added += 1

        self.queue_count.setText(f"{self.image_list.count()} / {MAX_BATCH_SIZE}")
        if len(paths) and added == 0 and self.image_list.count() >= MAX_BATCH_SIZE:
            self.status.setText(f"Maximaal {MAX_BATCH_SIZE} foto's per batch.")
        elif added:
            label = "foto" if added == 1 else "foto's"
            self.status.setText(f"{added} {label} toegevoegd.")
        if self.image_list.currentRow() < 0 and self.image_list.count():
            self.image_list.setCurrentRow(0)
        self._update_queue_state()
        if added:
            self._warm_up_cloud_if_needed()

    def remove_selected(self) -> None:
        row = self.image_list.currentRow()
        if row >= 0:
            self.image_list.takeItem(row)
            self.queue_count.setText(f"{self.image_list.count()} / {MAX_BATCH_SIZE}")
            if self.image_list.count():
                self.image_list.setCurrentRow(min(row, self.image_list.count() - 1))
            else:
                self.clear_preview()
            self._update_queue_state()

    def clear_queue(self) -> None:
        self.image_list.clear()
        self.queue_count.setText(f"0 / {MAX_BATCH_SIZE}")
        self.clear_preview()
        self._update_queue_state()

    def choose_output_folder(self) -> None:
        current_path = Path(self.output_path.text()).expanduser()
        start_directory = current_path if current_path.is_dir() else current_path.parent
        folder = QFileDialog.getExistingDirectory(self, "Kies uitvoermap", str(start_directory))
        if folder:
            self.output_path.setText(str(Path(folder).expanduser().resolve()))

    def _prepare_selected_output_dir(self) -> Path:
        output_dir = prepare_output_directory(self.output_path.text())
        with tempfile.NamedTemporaryFile(prefix=".mpr-write-test-", dir=output_dir):
            pass
        normalized_path = str(output_dir)
        if self.output_path.text() != normalized_path:
            self.output_path.setText(normalized_path)
        return output_dir

    def _remove_duplicate_queue_items(self, auto_orient: bool | None = None) -> tuple[int, int]:
        if auto_orient is None:
            auto_orient = self.auto_orient_choice.isChecked()
        seen: set[bytes] = set()
        duplicate_rows: list[int] = []
        unverified = 0
        for row in range(self.image_list.count()):
            item = self.image_list.item(row)
            path = Path(item.data(Qt.ItemDataRole.UserRole))
            try:
                digest = _decoded_image_digest(path, auto_orient)
            except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
                unverified += 1
                log.warning("Could not check image for duplicates (%s): %s", path.name, error)
                continue
            if digest in seen:
                duplicate_rows.append(row)
            else:
                seen.add(digest)

        for row in reversed(duplicate_rows):
            item = self.image_list.takeItem(row)
            del item

        duplicate_count = len(duplicate_rows)
        if duplicate_count:
            self.queue_count.setText(f"{self.image_list.count()} / {MAX_BATCH_SIZE}")
            self._update_queue_state()
            photo_label = "foto" if duplicate_count == 1 else "foto's"
            verb = "is" if duplicate_count == 1 else "zijn"
            duplicate_label = "dubbele vermelding" if duplicate_count == 1 else "dubbele vermeldingen"
            original_label = "Het originele bestand is niet verwijderd; één exemplaar wordt verwerkt."
            if duplicate_count > 1:
                original_label = "De originele bestanden zijn niet verwijderd; één exemplaar van elke afbeelding wordt verwerkt."
            message = (
                f"Er {verb} {duplicate_count} {photo_label} met identieke beeldpixels gevonden. "
                f"De {duplicate_label} {verb} uit de wachtrij verwijderd. {original_label}"
            )
            if unverified:
                message += f"\n\n{unverified} foto('s) konden niet op duplicaten worden gecontroleerd en blijven behouden."
            QMessageBox.information(self, "Dubbele foto's verwijderd", message)
        elif unverified:
            QMessageBox.warning(
                self,
                "Duplicatencontrole niet volledig",
                f"{unverified} foto('s) konden niet op duplicaten worden gecontroleerd. "
                "Deze foto's blijven behouden en worden normaal verwerkt.",
            )

        return duplicate_count, unverified

    def start_batch(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, "MPR Remove BG", "rustigggg")
            return
        if not self.image_list.count():
            self.status.setText("Voeg eerst ten minste een foto toe.")
            return

        try:
            output_dir = self._prepare_selected_output_dir()
        except (OSError, RuntimeError, ValueError) as error:
            QMessageBox.warning(
                self,
                "Uitvoermap niet beschikbaar",
                f"Kan niet opslaan in de geselecteerde map:\n{self.output_path.text()}\n\n{error}",
            )
            return

        auto_orient = self.auto_orient_choice.isChecked()
        self._remove_duplicate_queue_items(auto_orient)
        sources = [Path(self.image_list.item(row).data(Qt.ItemDataRole.UserRole)) for row in range(self.image_list.count())]
        for row in range(self.image_list.count()):
            self.image_list.item(row).setData(Qt.ItemDataRole.UserRole + 3, auto_orient)
        self._refresh_lite_list()
        background_color = self.background_choice.currentData()
        image_format = self.format_choice.currentData()
        
        use_cloud = self.cloud_choice.isChecked() and local_only_ram_gib() is None
        # Processing strategy:
        # 1. If Cloud is enabled → use Cloud (Modal) API
        # 2. If Cloud is disabled AND model selection is a Runware model → use Runware API
        # 3. Otherwise → use local rembg (default)
        model_key = None
        if not use_cloud and hasattr(self, 'model_choice'):
            selected_model = self.model_choice.currentData()
            # Only use Runware if explicitly selected (not rembg_local)
            if selected_model and selected_model != "rembg_local":
                model_key = selected_model
        
        log.info(f"Processing strategy: use_cloud={use_cloud}, model_key={model_key}")
        
        self.progress.setRange(0, len(sources))
        self.progress.setValue(0)
        self.status.setText("Cloud verwerking starten..." if use_cloud else "Lokale achtergrondverwijdering starten...")
        self.status.setToolTip(f"Uitvoer wordt opgeslagen in: {output_dir}")
        self._batch_output_dir = output_dir
        self._set_busy(True)
        self.worker = BatchWorker(
            sources,
            output_dir,
            image_format,
            self._cutout_dir,
            background_color,
            self.auto_crop_choice.isChecked(),
            self.quality_slider.value(),
            use_cloud=use_cloud,
            model_key=model_key,
            auto_orient=auto_orient,
        )
        self.worker.state_changed.connect(self.on_worker_state_changed)
        self.worker.model_progress.connect(self.on_model_progress)
        self.worker.item_started.connect(self.on_item_started)
        self.worker.item_finished.connect(self.on_item_finished)
        self.worker.progress_changed.connect(self.on_progress)
        self.worker.cloud_cost.connect(self.on_cloud_cost)
        self.worker.batch_finished.connect(self.on_batch_finished)
        self._batch_cost = 0.0
        for row in range(self.image_list.count()):
            self._set_item_status(row, "In wachtrij")
        self.worker.start()

    def _set_item_status(self, index: int, status: str, tooltip: str | None = None) -> None:
        item = self.image_list.item(index)
        if item is None:
            return
        item.setText(f"{Path(item.data(Qt.ItemDataRole.UserRole)).name}   ·   {status}")
        if tooltip is not None:
            item.setToolTip(tooltip)
        self._refresh_lite_list()

    def on_item_started(self, index: int) -> None:
        self._set_item_status(index, "⏳ Bezig...")

    def on_cloud_cost(self, batch_cost: float) -> None:
        from . import cloud

        self._batch_cost = batch_cost
        self.cost_label.setText(
            f"Cloud ≈ {cloud.format_cost(batch_cost)} deze batch · {cloud.format_cost(self._session_cost + batch_cost)} sessie"
        )
        self.cost_label.show()

    def on_item_finished(self, index: int, output_path: str, cutout_path: str, error: str) -> None:
        item = self.image_list.item(index)
        if item is None:
            return
        if error:
            if error.startswith("Niet verwerkt:"):
                self._set_item_status(index, "⏭ Overgeslagen", error)
            else:
                self._set_item_status(index, "✗ Mislukt", f"Fout: {error}")
            item.setData(Qt.ItemDataRole.UserRole + 1, "")
            item.setData(Qt.ItemDataRole.UserRole + 2, "")
        else:
            self._set_item_status(index, "✓ Verwerkt", output_path)
            item.setData(Qt.ItemDataRole.UserRole + 1, output_path)
            item.setData(Qt.ItemDataRole.UserRole + 2, cutout_path)
        self._refresh_lite_list()
        if index == self.image_list.currentRow():
            self.update_preview(index)

    def on_progress(self, value: int, total: int) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(value)

    def on_model_progress(self, percent: int) -> None:
        self.progress.setRange(0, 100)
        self.progress.setValue(percent)
        self.status.setText(f"Model downloaden... {percent}%")

    def on_worker_state_changed(self, message: str) -> None:
        self.status.setText(message)
        if message.startswith("Model laden"):
            self.progress.setRange(0, 0)

    def on_batch_finished(self, succeeded: int, failed: int) -> None:
        self._set_busy(False)
        self._session_cost += self._batch_cost
        if self._batch_cost:
            from . import cloud

            self.cost_label.setText(
                f"Cloud ≈ {cloud.format_cost(self._batch_cost)} deze batch · {cloud.format_cost(self._session_cost)} sessie"
            )
            log.info("Geschatte cloudkosten batch: %s, sessie: %s", self._batch_cost, self._session_cost)
        self._batch_cost = 0.0
        for row in range(self.image_list.count()):
            text = self.image_list.item(row).text()
            if text.endswith("In wachtrij") or text.endswith("Bezig..."):
                self._set_item_status(row, "Gereed")
        self.progress.setValue(succeeded + failed)
        authentication_error = self.worker.runware_authentication_error if self.worker is not None else None
        self.status.setText(
            f"Runware-sleutel afgewezen · {succeeded} verwerkt, {failed} niet verwerkt."
            if authentication_error
            else f"Klaar: {succeeded} verwerkt, {failed} mislukt."
        )
        if self._batch_output_dir is not None:
            self.status.setToolTip(f"Uitvoermap: {self._batch_output_dir}")
        if authentication_error:
            QMessageBox.warning(
                self,
                "Runware heeft de API-sleutel afgewezen",
                f"{authentication_error}\n\nNiet-gestarte foto's zijn overgeslagen; verzoeken die al liepen "
                "kunnen nog afronden. "
                "Controleer of de sleutel is ingetrokken, vervang deze of kies Lokaal voor de volgende batch.",
            )
    def _advance_activity(self) -> None:
        self._spinner_index = (self._spinner_index + 1) % len(self._spinner_frames)
        self.activity.setText(self._spinner_frames[self._spinner_index])

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        if busy:
            self._activity_timer.start()
            self._advance_activity()
        else:
            self._activity_timer.stop()
            self.activity.setText("")
        self.progress.setVisible(busy)
        for widget in (
            self.add_button,
            self.remove_button,
            self.clear_button,
            self.browse_button,
            self.lite_output_choose_button,
            self.image_list,
            self.api_key_button,
        ):
            widget.setEnabled(not busy)
        self.background_choice.setEnabled(not busy)
        self.auto_crop_choice.setEnabled(not busy)
        self.auto_orient_choice.setEnabled(not busy)
        self.lite_auto_orient_choice.setEnabled(not busy)
        self.cloud_choice.setEnabled(not busy)
        self.lite_engine.setEnabled(not busy)
        self.lite_start.setEnabled(not busy)
        self.lite_drop.setEnabled(not busy)
        self.lite_add.setEnabled(not busy)
        self.lite_list.setEnabled(not busy)
        self._update_lite_queue_actions()
        self.format_choice.setEnabled(not busy)
        self.output_path.setEnabled(not busy)
        self._update_quality_enabled()
        self._update_editor_controls()

    def _on_cloud_toggled(self, checked: bool) -> None:
        # Disable Runware model selector when cloud is enabled
        if hasattr(self, 'model_choice'):
            self.model_choice.setEnabled(not checked)
        if hasattr(self, 'model_label'):
            self.model_label.setEnabled(not checked)
        
        if not checked:
            self._resume_local_model()
            return
        ram = local_only_ram_gib()
        if ram is not None:
            self.cloud_choice.blockSignals(True)
            self.cloud_choice.setChecked(False)
            self.cloud_choice.blockSignals(False)
            QMessageBox.information(
                self,
                "Cloud niet beschikbaar",
                f"Deze computer heeft ongeveer {ram:.0f} GB RAM. Dat is genoeg om de foto's lokaal te verwerken, "
                "dus Cloud (Modal) is hier uitgeschakeld.\n\n"
                "Lokaal verwerken is gratis, houdt je foto's op deze computer en geeft precies hetzelfde resultaat.\n\n"
                "Cloud is bedoeld voor computers met minder RAM (minder dan 16 GB), waar lokaal verwerken traag of onstabiel kan zijn.",
            )
            return
        if importlib.util.find_spec("modal") is None:
            self.cloud_choice.blockSignals(True)
            self.cloud_choice.setChecked(False)
            self.cloud_choice.blockSignals(False)
            QMessageBox.information(
                self,
                "Cloud niet beschikbaar",
                "Cloud (Modal) is niet beschikbaar in deze versie van het programma. "
                "De foto's worden lokaal verwerkt.",
            )
            return
        answer = QMessageBox.question(
            self,
            "Cloud verwerken",
            "Met Cloud (Modal) worden je foto's naar een server van Modal geüpload om de achtergrond te verwijderen. "
            "Dat kost tegoed en werkt alleen met internet.\n\nWeet je zeker dat je dit wilt?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            self.cloud_choice.setChecked(False)
            return
        self._stop_local_model()
        self._warm_up_cloud_if_needed(force=True)

    def _stop_local_model(self) -> None:
        # On low-RAM PCs the idle local model slows the cloud batch down, so free it while cloud is on.
        loader = self.model_loader
        if loader is not None and loader.isRunning():
            loader.cancel()
        else:
            release_model()
        self.status.setText("Cloud actief: cloud wordt alvast opgestart (±1 min), lokaal model gestopt.")

    def _resume_local_model(self) -> None:
        loader = self.model_loader
        if loader is not None and loader.isRunning():
            loader.resume()
        elif not model_loaded():
            self.status.setText("Lokaal model wordt geladen wanneer je Lokaal kiest of een lokale batch start.")

    def _has_unprocessed_photos(self) -> bool:
        return any(
            not self.image_list.item(row).data(Qt.ItemDataRole.UserRole + 1)
            for row in range(self.image_list.count())
        )

    def _warm_up_cloud_if_needed(self, force: bool = False) -> None:
        # Starting a server costs money, so only do it when a cloud batch is actually likely to follow;
        # `force` is used right after the user explicitly switched Cloud on, so the cold start overlaps with adding photos.
        if self._busy or not self.cloud_choice.isChecked() or not (force or self._has_unprocessed_photos()):
            return
        now = time.monotonic()
        if now - self._last_cloud_warm_up < CLOUD_WARM_UP_INTERVAL_SECONDS:
            return
        self._last_cloud_warm_up = now
        from . import cloud

        threading.Thread(target=cloud.warm_up, daemon=True).start()

    def on_background_changed(self) -> None:
        transparent = self.background_choice.currentData() is None
        if transparent:
            self.format_choice.setCurrentData("PNG")
        self.format_choice.setItemUnavailable("JPEG", transparent)

    def _on_model_changed(self, index: int) -> None:
        """Handle Runware model selection change."""
        if index >= 0:
            model_key = self.model_choice.currentData()
            set_runware_model(model_key)
            model = get_all_models().get(model_key)
            if model:
                log.info(f"Model changed to: {model.name} (quality: {model.quality}/100, speed: {model.speed}/100)")
            if model_key == "rembg_local" and not self.cloud_choice.isChecked():
                self.preload_model()

    def _on_model_activated(self, index: int) -> None:
        if (
            index >= 0
            and self.model_choice.itemData(index) == "rembg_local"
            and not self.cloud_choice.isChecked()
        ):
            self.preload_model()

    def _on_quality_changed(self, value: int) -> None:
        self.quality_value.setText(f"{value}%")

    def _update_quality_enabled(self) -> None:
        enabled = self.format_choice.isEnabled() and self.format_choice.currentData() == "JPEG"
        self.quality_slider.setEnabled(enabled)
        self.quality_recommend_button.setEnabled(enabled)

    def update_preview(self, row: int) -> None:
        if row < 0 or row >= self.image_list.count():
            self.clear_preview()
            return
        item = self.image_list.item(row)
        source_path = Path(item.data(Qt.ItemDataRole.UserRole))
        auto_orient = self._orientation_for_item(item)
        output_path = item.data(Qt.ItemDataRole.UserRole + 1)
        self.preview_status.setText(source_path.name)
        self._show_image(self.source_preview[1], source_path, auto_orient=auto_orient)
        if self._editor is not None and self._editor_source == source_path:
            self._render_editor()
            self._update_editor_controls()
            return
        self._clear_editor()
        cutout_path = item.data(Qt.ItemDataRole.UserRole + 2)
        if cutout_path and Path(cutout_path).exists():
            self._open_editor(source_path, Path(cutout_path), auto_orient)
            return
        if output_path and Path(output_path).exists():
            self._show_image(self.result_preview[1], Path(output_path), self.result_scroll.contentsRect().size())
        else:
            self.result_preview[1].setPixmap(QPixmap())
            self.result_preview[1].setText("Verwerk eerst de batch")

    def _open_editor(self, source: Path, cutout_path: Path, auto_orient: bool = False) -> None:
        try:
            with Image.open(cutout_path) as opened:
                cutout = opened.convert("RGBA")
            editor = RestoreEditor(
                cutout,
                load_source_rgba(source, auto_orient),
                self.background_choice.currentData(),
                self.auto_crop_choice.isChecked(),
            )
        except OSError as error:
            log.error("Bewerken niet mogelijk (%s): %s", source.name, error, exc_info=True)
            self.status.setText(f"Bewerken niet mogelijk: {error}")
            return
        self._editor = editor
        self._editor_source = source
        self._zoom = 100
        self._render_editor()
        self._update_editor_controls()

    @staticmethod
    def _show_image(
        label: QLabel,
        path: Path,
        size: QSize | None = None,
        auto_orient: bool = False,
    ) -> None:
        reader = QImageReader(str(path))
        reader.setAutoTransform(auto_orient)
        pixmap = QPixmap.fromImage(reader.read())
        if pixmap.isNull():
            label.setPixmap(QPixmap())
            label.setText("Voorbeeld niet beschikbaar")
            return
        label.setText("")
        label.setPixmap(pixmap.scaled(size or label.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def clear_preview(self) -> None:
        self._clear_editor()
        self.preview_status.setText("Selecteer een foto")
        for label in (self.source_preview[1], self.result_preview[1]):
            label.setPixmap(QPixmap())
            label.setText("Geen voorbeeld")

    def _current_source(self) -> Path | None:
        row = self.image_list.currentRow()
        if row < 0:
            return None
        return Path(self.image_list.item(row).data(Qt.ItemDataRole.UserRole))

    def _render_editor(self) -> None:
        if self._editor is None:
            return
        label = self.result_preview[1]
        area = self.result_scroll.contentsRect()
        if area.width() < 2 or area.height() < 2:
            return
        image = self._editor.preview_image()
        fit = min(area.width() / image.width, area.height() / image.height)
        scale = fit * self._zoom / 100
        size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
        if size != image.size:
            image = image.resize(size, Image.Resampling.BILINEAR)
        if image.mode == "RGBA":
            fmt, channels = QImage.Format.Format_RGBA8888, 4
        else:
            image = image.convert("RGB")
            fmt, channels = QImage.Format.Format_RGB888, 3
        data = image.tobytes()
        qimage = QImage(data, image.width, image.height, image.width * channels, fmt).copy()
        label.setMinimumSize(QSize(*size))
        label.setText("")
        label.setPixmap(QPixmap.fromImage(qimage))
        label.refresh_hover()

    def _on_result_resized(self) -> None:
        if self._editor is not None:
            self._render_editor()

    def _on_zoom_step(self, direction: int) -> None:
        if self._editor is None:
            return
        label = self.result_preview[1]
        viewport = self.result_scroll.viewport()
        anchor = label.anchor_point()
        cursor_in_view = label.mapTo(viewport, label.cursor_position().toPoint()) if anchor else viewport.rect().center()
        self._zoom = max(100, min(400, self._zoom + direction * 25))
        self._render_editor()
        if anchor is not None:
            self._keep_point_under_cursor(anchor, cursor_in_view)
        QTimer.singleShot(0, label.refresh_hover)

    def _keep_point_under_cursor(self, anchor: tuple[float, float], cursor_in_view: QPoint) -> None:
        # Zoom towards the mouse: scroll so the image point that was under it stays under it.
        label = self.result_preview[1]
        pixmap = label.pixmap()
        viewport = self.result_scroll.viewport()
        # A scrollbar appearing changes the viewport, so repeat until the sizes settle.
        for _ in range(3):
            size = QSize(max(viewport.width(), pixmap.width()), max(viewport.height(), pixmap.height()))
            if label.size() == size:
                break
            label.resize(size)
        width, height = label.width(), label.height()
        content_x = (width - pixmap.width()) / 2 + anchor[0] * pixmap.width()
        content_y = (height - pixmap.height()) / 2 + anchor[1] * pixmap.height()
        self.result_scroll.horizontalScrollBar().setValue(round(content_x - cursor_in_view.x()))
        self.result_scroll.verticalScrollBar().setValue(round(content_y - cursor_in_view.y()))
        label.refresh_hover()

    def _on_brush_size_changed(self, value: int) -> None:
        self.result_preview[1].set_brush_radius(value / 400)

    def _on_stroke_point(self, x: float, y: float, first: bool, erase: bool) -> None:
        if self._editor is None:
            return
        self._editor.stroke_to(x, y, self.brush_size.value() / 400, first, erase)
        self._render_editor()
        self._update_editor_controls()

    def _on_stroke_finished(self) -> None:
        if self._editor is not None:
            self._editor.end_stroke()
        self._update_editor_controls()

    def _on_brush_toggled(self, _checked: bool) -> None:
        self._apply_brush_mode()

    def _apply_brush_mode(self) -> None:
        erase = self.erase_button.isChecked()
        active = (self.brush_button.isChecked() or erase) and self._editor is not None and not self._busy
        self.result_preview[1].set_brush_enabled(active, erase)
        if active and erase:
            self.status.setText("Wisser actief: schilder over resten die transparant moeten worden.")
        elif active:
            self.status.setText("Herstelkwast actief: schilder over de gebieden die terug moeten.")

    def _reset_restore_brush(self) -> None:
        if self._editor is None:
            return
        self._editor.reset()
        self._render_editor()
        self._update_editor_controls()

    def show_recent_updates(self) -> None:
        sections = []
        for version, items in RECENT_UPDATES:
            sections.append(f"Versie {version}\n" + "\n".join(f"  • {item}" for item in items))
        QMessageBox.information(self, "Laatste updates", "\n\n".join(sections))

    def export_support_log(self) -> None:
        try:
            contents = support_log_text()
        except OSError as error:
            QMessageBox.warning(self, "Logboek niet beschikbaar", f"Het logboek kon niet worden gelezen:\n{error}")
            return
        if not contents:
            QMessageBox.information(self, "Logboek niet beschikbaar", "Er is nog geen logboek om te exporteren.")
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Logboek controleren en exporteren")
        dialog.resize(820, 560)
        layout = QVBoxLayout(dialog)
        notice = QLabel(
            "Controleer de opgeschoonde tekst voordat je deze deelt. Herkenbare sleutels en tokens, lokale "
            "gebruikerspaden en fotobestandsnamen zijn automatisch verborgen; pas de tekst hieronder zo nodig aan."
        )
        notice.setWordWrap(True)
        layout.addWidget(notice)
        preview = QPlainTextEdit()
        preview.setPlainText(contents)
        preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(preview, 1)
        buttons = QHBoxLayout()
        buttons.addStretch()
        save_button = QPushButton("Opslaan als...")
        close_button = QPushButton("Sluiten")
        buttons.addWidget(save_button)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

        def save_preview() -> None:
            destination, _ = QFileDialog.getSaveFileName(
                dialog,
                "Opgeschoond logboek opslaan",
                "mpr-remove-bg-support-log.txt",
                "Tekstbestanden (*.txt)",
            )
            if not destination:
                return
            try:
                Path(destination).write_text(preview.toPlainText(), encoding="utf-8")
            except OSError as error:
                QMessageBox.warning(dialog, "Exporteren mislukt", f"Het logboek kon niet worden opgeslagen:\n{error}")
                return
            QMessageBox.information(dialog, "Logboek opgeslagen", "Controleer het bestand voordat je het deelt.")
            dialog.accept()

        save_button.clicked.connect(save_preview)
        close_button.clicked.connect(dialog.reject)
        dialog.exec()

    def manage_api_keys(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("API-sleutels beheren")
        dialog.setMinimumWidth(440)
        layout = QVBoxLayout(dialog)
        description = QLabel(
            "Voeg hier je eigen Runware API-sleutel toe. Als je Runware kiest, worden je foto's naar Runware "
            "gestuurd en kunnen providerkosten gelden. Lokaal verwerken blijft beschikbaar zonder sleutel. "
            "De sleutel wordt met Windows DPAPI voor dit Windows-account opgeslagen; Modal-gegevens zijn apart."
        )
        description.setWordWrap(True)
        layout.addWidget(description)
        try:
            configured = load_runware_api_key()
        except OSError as error:
            QMessageBox.warning(self, "API-sleutel niet beschikbaar", str(error))
            return
        key_status = QLabel(
            "Een Runware-sleutel is beschikbaar voor dit account."
            if configured
            else "Er is geen Runware-sleutel opgeslagen."
        )
        layout.addWidget(key_status)
        key_input = QLineEdit()
        key_input.setEchoMode(QLineEdit.EchoMode.Password)
        key_input.setPlaceholderText("Plak een nieuwe Runware API-sleutel")
        layout.addWidget(key_input)
        buttons = QHBoxLayout()
        buttons.addStretch()
        save_button = QPushButton("Opslaan")
        remove_button = QPushButton("Verwijderen")
        close_button = QPushButton("Sluiten")
        buttons.addWidget(save_button)
        buttons.addWidget(remove_button)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

        def save_key() -> None:
            api_key = key_input.text().strip()
            if not api_key:
                QMessageBox.warning(dialog, "API-sleutel ontbreekt", "Plak eerst je Runware API-sleutel.")
                return
            try:
                save_runware_api_key(api_key)
            except LegacyRunwareKeyCleanupError as error:
                key_input.clear()
                key_status.setText("Sleutel opgeslagen, maar een oude leesbare kopie kon niet worden verwijderd.")
                QMessageBox.warning(dialog, "Oude sleutelkopie", str(error))
                return
            except (OSError, ValueError) as error:
                QMessageBox.warning(dialog, "Opslaan mislukt", str(error))
                return
            key_input.clear()
            key_status.setText("Een Runware-sleutel is beschikbaar voor dit account.")
            QMessageBox.information(dialog, "API-sleutel opgeslagen", "De sleutel is versleuteld opgeslagen.")

        def remove_key() -> None:
            answer = QMessageBox.question(
                dialog,
                "Runware-sleutel verwijderen",
                "Wil je de opgeslagen Runware-sleutel van deze Windows-account verwijderen?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            try:
                remove_runware_api_key()
            except (OSError, LegacyRunwareKeyCleanupError) as error:
                key_status.setText("De sleutel is mogelijk nog aanwezig in een oude tokenconfiguratie.")
                QMessageBox.warning(dialog, "Verwijderen niet voltooid", str(error))
                return
            key_input.clear()
            key_status.setText("Er is geen Runware-sleutel opgeslagen.")
            QMessageBox.information(dialog, "API-sleutel verwijderd", "Runware is uitgeschakeld; Lokaal blijft beschikbaar.")

        save_button.clicked.connect(save_key)
        remove_button.clicked.connect(remove_key)
        close_button.clicked.connect(dialog.reject)
        dialog.exec()

    def check_for_updates(self) -> None:
        self.update_checker = UpdateChecker(__version__)
        self.update_checker.update_found.connect(self.on_update_found)
        self.update_checker.start()

    def on_update_found(self, info: UpdateInfo) -> None:
        self._update_info = info
        self.update_label.setText(f"Nieuwe versie {info.version} beschikbaar – klik om te installeren")
        self.update_label.setToolTip("Installeert de nieuwe versie en start het programma opnieuw op.")
        self.update_label.show()
        self._blink_phase = 0.0
        self._update_blink_timer.start()
        answer = QMessageBox.question(
            self,
            "Update beschikbaar",
            f"Versie {info.version} is beschikbaar.\n\nWil je de update nu downloaden en installeren?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.open_update_page()

    def _blink_update_label(self) -> None:
        self._blink_phase += 0.12
        mix = (math.sin(self._blink_phase) + 1) / 2
        base = QColor(getattr(self, "_muted_color", "#a0a0a0"))
        red = QColor("#ff2d2d")
        color = QColor(*(round(b + (r - b) * mix) for b, r in zip(base.getRgb()[:3], red.getRgb()[:3])))
        self.update_label.setStyleSheet(f"font-weight: 600; color: {color.name()};")

    def _stop_update_blink(self) -> None:
        self._update_blink_timer.stop()
        self.update_label.setStyleSheet("font-weight: 600;")

    def open_update_page(self) -> None:
        if self._update_info is None or (self.update_downloader is not None and self.update_downloader.isRunning()):
            return
        if self._busy:
            QMessageBox.information(self, "Update", "Wacht tot de batch klaar is en klik dan opnieuw om te updaten.")
            return
        self._stop_update_blink()
        self.update_label.setText("Update ophalen...")
        app_dir = Path(sys.executable).parent if getattr(sys, "frozen", False) else None
        self.update_downloader = UpdateDownloader(self._update_info, Path.home() / "Downloads", app_dir)
        self.update_downloader.install_ready.connect(self.on_update_install_ready)
        self.update_downloader.finished_ok.connect(self.on_update_downloaded)
        self.update_downloader.failed.connect(self.on_update_failed)
        self.update_downloader.start()

    def on_update_install_ready(self, staging: str) -> None:
        self._install_patch(staging)

    def _install_patch(self, staging: str) -> None:
        self.update_label.setText("Update installeren...")
        try:
            install_and_restart(Path(staging), Path(sys.executable).parent, Path(sys.executable))
        except Exception as error:
            log.exception("Update voorbereiden mislukt")
            self.update_label.setText("Update installeren mislukt")
            self._offer_manual_zip_download(f"De update kon niet worden voorbereid:\n\n{error}")
            return
        self.close()
        QApplication.quit()

    def on_update_downloaded(self, path: str) -> None:
        version = self._update_info.version if self._update_info else ""
        self.update_label.setText(f"Update {version} gedownload – klik om de map te openen")
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])  # noqa: S603, S607
        QMessageBox.information(
            self,
            "Update gedownload",
            f"De nieuwe versie staat in je map Downloads:\n{path}\n\n"
            "Sluit dit programma en pak de zip uit over de oude programmamap (kies 'Bestanden vervangen').",
        )

    def on_update_failed(self, message: str) -> None:
        self.update_label.setText("Update downloaden mislukt – klik om opnieuw te proberen")
        self._offer_manual_zip_download(f"De update kon niet automatisch worden afgerond:\n\n{message}")

    def _offer_manual_zip_download(self, failure_message: str) -> None:
        info = self._update_info
        version = f" ({info.version})" if info is not None else ""
        answer = QMessageBox.question(
            self,
            "Automatische update mislukt",
            f"{failure_message}\n\nWil je de ZIP{version} handmatig downloaden?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if info is None or not info.url:
            QMessageBox.warning(self, "Update", "Er is geen downloadlink beschikbaar voor deze update.")
            return
        if not QDesktopServices.openUrl(QUrl(info.url)):
            QMessageBox.warning(self, "Update", "De downloadlink kon niet in je browser worden geopend.")
            return
        self.update_label.setText("Update-ZIP openen in browser...")

    def _undo_stroke(self) -> None:
        focused = QApplication.focusWidget()
        if isinstance(focused, QLineEdit):
            focused.undo()
            return
        if self._editor is None or self._busy or not self._editor.undo():
            return
        self._render_editor()
        self._update_editor_controls()

    def _on_pan(self, dx: int, dy: int) -> None:
        horizontal = self.result_scroll.horizontalScrollBar()
        vertical = self.result_scroll.verticalScrollBar()
        horizontal.setValue(horizontal.value() + dx)
        vertical.setValue(vertical.value() + dy)

    def _on_editor_settings_changed(self, *_: object) -> None:
        if self._editor is None:
            return
        self._editor.background_color = self.background_choice.currentData()
        self._editor.auto_crop = self.auto_crop_choice.isChecked()
        self._render_editor()

    def _update_editor_controls(self) -> None:
        ready = self._editor is not None and not self._busy
        self.save_button.setEnabled(ready)
        self.brush_button.setEnabled(ready)
        self.erase_button.setEnabled(ready)
        self.brush_size.setEnabled(ready)
        self.brush_reset_button.setEnabled(ready and self._editor.has_edits)
        self.undo_button.setEnabled(ready and self._editor.can_undo)
        if not ready and self.brush_mode_group.checkedButton() is not None:
            self.brush_mode_group.setExclusive(False)
            self.brush_button.setChecked(False)
            self.erase_button.setChecked(False)
            self.brush_mode_group.setExclusive(True)
        self._apply_brush_mode()

    def _clear_editor(self) -> None:
        self._editor = None
        self._editor_source = None
        self.result_preview[1].setMinimumSize(0, 0)
        self._zoom = 100
        self._update_editor_controls()

    def save_result(self) -> None:
        if self._editor is None or self._editor_source is None:
            return
        try:
            output_dir = self._prepare_selected_output_dir()
            saved = save_cutout(
                self._editor.full_resolution_cutout(),
                self._editor_source,
                output_dir,
                self.format_choice.currentData(),
                self.background_choice.currentData(),
                self.auto_crop_choice.isChecked(),
                DEFAULT_SHADOW_CUTOFF,
                self.quality_slider.value(),
            )
        except (OSError, ValueError) as error:
            log.error("Opslaan mislukt: %s", error, exc_info=True)
            QMessageBox.warning(self, "Opslaan mislukt", str(error))
            return

        item = self.image_list.currentItem()
        if item is not None:
            item.setText(f"{self._editor_source.name}   ·   Opgeslagen")
            item.setToolTip(str(saved))
            item.setData(Qt.ItemDataRole.UserRole + 1, str(saved))
        self.status.setText(f"Opgeslagen: {saved.name}")
        self.status.setToolTip(f"Bestand opgeslagen in: {saved}")

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        self.add_images(paths)
        event.acceptProposedAction()

def main() -> None:
    setup_logging(__version__)
    ram = total_memory_gib()
    log.info("RAM: %s | zuinige modus: %s", f"{ram:.1f} GiB" if ram else "onbekend", use_low_memory_mode())
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MPR.RemoveBG")
    
    # Load API keys from token file
    from .cloud import load_shared_token, load_runware_api_key
    load_shared_token()
    load_runware_api_key()
    
    application = QApplication([])
    application.setApplicationName("MPR Remove BG")
    application.setStyle("Fusion")
    
    # Find assets folder (works in both dev and PyInstaller builds)
    icon_path = Path(__file__).parent / "assets" / "mpr_icon.ico"
    if not icon_path.exists():
        # Try _internal/assets folder (PyInstaller onedir structure)
        icon_path = Path(sys.executable).parent / "_internal" / "assets" / "mpr_icon.ico"
    if not icon_path.exists():
        # Try alternative path
        icon_path = Path(sys.executable).parent / "assets" / "mpr_icon.ico"
    
    if icon_path.exists():
        application.setWindowIcon(QIcon(str(icon_path)))
    
    window = MainWindow()
    window.show()
    # Confirm to the updater that a freshly installed update started successfully (see updater.py).
    QTimer.singleShot(3000, mark_update_healthy)
    QTimer.singleShot(100, window.start_background_tasks)
    application.exec()