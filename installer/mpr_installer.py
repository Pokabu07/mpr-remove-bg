import ctypes
import os
import shutil
import subprocess
import sys
import zipfile
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QCloseEvent, QColor, QFont, QIcon, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

APP_NAME = "MPR Remove BG"
EXE_NAME = "MPR Remove BG.exe"
BACKGROUND = "#101010"
PANEL_ALT = "#121212"
TEXT = "#ededed"
MUTED = "#a0a0a0"
BORDER = "#383838"
PRIMARY = "#c8102e"
PRIMARY_HOVER = "#e01938"


def _resource(*parts: str) -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).parent)).joinpath(*parts)


def _version() -> str:
    try:
        return _resource("payload", "version.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def install_files(payload: Path, target: Path, on_progress: Callable[[int, int], None]) -> None:
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    with zipfile.ZipFile(payload) as archive:
        members = archive.infolist()
        for index, member in enumerate(members, start=1):
            archive.extract(member, target)
            on_progress(index, len(members))


def create_shortcut(exe: Path, desktop: Path) -> None:
    script = (
        "$shell = New-Object -ComObject WScript.Shell; "
        "$link = $shell.CreateShortcut((Join-Path $env:MPR_DESKTOP 'MPR Remove BG.lnk')); "
        "$link.TargetPath = $env:MPR_EXE; "
        "$link.WorkingDirectory = Split-Path -Parent $env:MPR_EXE; "
        "$link.IconLocation = $env:MPR_EXE; "
        "$link.Save()"
    )
    env = {**os.environ, "MPR_DESKTOP": str(desktop), "MPR_EXE": str(exe)}
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        check=True,
        env=env,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


class InstallWorker(QThread):
    progress_changed = Signal(int, int)
    succeeded = Signal()
    failed = Signal(str)

    def __init__(self, payload: Path, target: Path, desktop: Path | None) -> None:
        super().__init__()
        self.payload = payload
        self.target = target
        self.desktop = desktop

    def run(self) -> None:
        try:
            install_files(self.payload, self.target, lambda done, total: self.progress_changed.emit(done, total))
            if self.desktop is not None:
                create_shortcut(self.target / EXE_NAME, self.desktop)
        except PermissionError:
            self.failed.emit("Kan de bestanden niet vervangen. Sluit MPR Remove BG als het open staat en probeer het opnieuw.")
        except (OSError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
            self.failed.emit(str(error))
        else:
            self.succeeded.emit()


class InstallerWindow(QWidget):
    def __init__(self, payload: Path) -> None:
        super().__init__()
        self.payload = payload
        self.target = Path(os.environ["ProgramFiles"]) / APP_NAME
        self.worker: InstallWorker | None = None
        self.setWindowTitle(f"MPR Remove BG - Installatie {_version()}".strip())
        self.setWindowIcon(QIcon(str(_resource("assets", "mpr_icon.ico"))))
        self.setFixedSize(560, 420)
        self.setStyleSheet(self._stylesheet())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(18)
        layout.addLayout(self._header())

        self.pages = QStackedWidget()
        self.pages.addWidget(self._welcome_page())
        self.pages.addWidget(self._progress_page())
        self.pages.addWidget(self._finish_page())
        layout.addWidget(self.pages, 1)
        self._apply_dark_title_bar()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.worker is not None:
            self.worker.wait(3000)
        super().closeEvent(event)
        if self.worker is not None and self.worker.isRunning():
            os._exit(0)

    def _header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        logo = QLabel()
        pixmap = QPixmap(str(_resource("assets", "mpr_logo.png")))
        if not pixmap.isNull():
            logo.setPixmap(pixmap.scaledToHeight(58, Qt.TransformationMode.SmoothTransformation))
        row.addWidget(logo)
        row.addSpacing(16)
        titles = QVBoxLayout()
        title = QLabel(APP_NAME)
        title.setObjectName("title")
        subtitle = QLabel(f"Installatie · versie {_version()}" if _version() else "Installatie")
        subtitle.setObjectName("muted")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        row.addLayout(titles)
        row.addStretch(1)
        return row

    def _welcome_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        heading = QLabel("Welkom bij MPR Remove BG")
        heading.setObjectName("sectionTitle")
        body = QLabel(
            f"MPR Remove BG wordt geïnstalleerd in:\n{self.target}\n\n"
            "Windows vraagt mogelijk om administratorrechten. Die zijn nodig om in Program Files te installeren."
        )
        body.setObjectName("muted")
        body.setWordWrap(True)
        self.desktop_check = QCheckBox("Snelkoppeling op het bureaublad maken")
        self.desktop_check.setChecked(True)
        buttons = QHBoxLayout()
        cancel = QPushButton("Annuleren")
        cancel.clicked.connect(self.close)
        install = QPushButton("Installeren")
        install.setObjectName("primary")
        install.setDefault(True)
        install.clicked.connect(self.start_install)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(install)
        layout.addWidget(heading)
        layout.addSpacing(6)
        layout.addWidget(body)
        layout.addSpacing(10)
        layout.addWidget(self.desktop_check)
        layout.addStretch(1)
        layout.addLayout(buttons)
        return page

    def _progress_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.progress_status = QLabel("Bestanden kopiëren...")
        self.progress_status.setObjectName("sectionTitle")
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 0)
        layout.addStretch(1)
        layout.addWidget(self.progress_status)
        layout.addSpacing(8)
        layout.addWidget(self.progress)
        layout.addStretch(2)
        return page

    def _finish_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        heading = QLabel("Installatie voltooid")
        heading.setObjectName("sectionTitle")
        body = QLabel(f"MPR Remove BG is geïnstalleerd in:\n{self.target}")
        body.setObjectName("muted")
        body.setWordWrap(True)
        self.start_check = QCheckBox("MPR Remove BG starten")
        self.start_check.setChecked(True)
        close = QPushButton("Sluiten")
        close.setObjectName("primary")
        close.setDefault(True)
        close.clicked.connect(self.finish)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(close)
        layout.addWidget(heading)
        layout.addSpacing(6)
        layout.addWidget(body)
        layout.addSpacing(10)
        layout.addWidget(self.start_check)
        layout.addStretch(1)
        layout.addLayout(buttons)
        return page

    def start_install(self) -> None:
        self.pages.setCurrentIndex(1)
        desktop = Path(self._desktop_folder()) if self.desktop_check.isChecked() else None
        self.worker = InstallWorker(self.payload, self.target, desktop)
        self.worker.progress_changed.connect(self._on_progress)
        self.worker.succeeded.connect(self._on_succeeded)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setRange(0, total)
        self.progress.setValue(done)

    def _on_succeeded(self) -> None:
        self.pages.setCurrentIndex(2)

    def _on_failed(self, message: str) -> None:
        self.pages.setCurrentIndex(0)
        QMessageBox.critical(self, "Installatie mislukt", message)

    def finish(self) -> None:
        if self.start_check.isChecked():
            subprocess.Popen(["explorer.exe", str(self.target / EXE_NAME)])
        self.close()

    @staticmethod
    def _desktop_folder() -> str:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            value, _ = winreg.QueryValueEx(key, "Desktop")
        return os.path.expandvars(value)

    def _apply_dark_title_bar(self) -> None:
        if sys.platform != "win32":
            return
        hwnd = int(self.winId())
        dark = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        for attribute, color in ((35, 0x000000), (36, 0xFFFFFF)):
            value = ctypes.c_uint32(color)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value))

    @staticmethod
    def _stylesheet() -> str:
        return (
            f"InstallerWindow, QWidget {{ background: {BACKGROUND}; color: {TEXT}; font-family: 'Segoe UI'; font-size: 10pt; }}"
            "QLabel { background: transparent; }"
            f"QLabel#title {{ font-size: 21pt; font-weight: 700; color: {TEXT}; }}"
            f"QLabel#sectionTitle {{ font-size: 12pt; font-weight: 600; color: {TEXT}; }}"
            f"QLabel#muted {{ color: {MUTED}; }}"
            f"QCheckBox {{ color: {MUTED}; font-weight: 600; spacing: 6px; }}"
            f"QCheckBox::indicator {{ width: 16px; height: 16px; background: {PANEL_ALT}; border: 2px solid {BORDER}; border-radius: 3px; }}"
            f"QCheckBox::indicator:checked {{ background: {PRIMARY}; border-color: {PRIMARY_HOVER}; }}"
            f"QPushButton {{ color: {TEXT}; background: {PANEL_ALT}; border: 2px solid {BORDER}; border-radius: 6px; padding: 9px 18px; }}"
            f"QPushButton:hover {{ background: #191919; }}"
            f"QPushButton:pressed {{ background: {BACKGROUND}; }}"
            f"QPushButton#primary {{ color: #ffffff; background: {PRIMARY}; border-color: {PRIMARY}; font-weight: 650; }}"
            f"QPushButton#primary:hover {{ background: {PRIMARY_HOVER}; border-color: {PRIMARY_HOVER}; }}"
            f"QProgressBar {{ background: {PANEL_ALT}; border: 0; border-radius: 3px; max-height: 7px; min-height: 7px; }}"
            f"QProgressBar::chunk {{ background: {PRIMARY}; border-radius: 3px; }}"
        )


def _apply_dark_palette(application: QApplication) -> None:
    palette = QPalette()
    for role, color in (
        (QPalette.ColorRole.Window, BACKGROUND),
        (QPalette.ColorRole.WindowText, TEXT),
        (QPalette.ColorRole.Base, PANEL_ALT),
        (QPalette.ColorRole.AlternateBase, BACKGROUND),
        (QPalette.ColorRole.Text, TEXT),
        (QPalette.ColorRole.Button, PANEL_ALT),
        (QPalette.ColorRole.ButtonText, TEXT),
        (QPalette.ColorRole.Highlight, PRIMARY),
        (QPalette.ColorRole.HighlightedText, "#ffffff"),
    ):
        palette.setColor(role, QColor(color))
    application.setPalette(palette)


def main() -> None:
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MPR.RemoveBG.Installer")
    application = QApplication([])
    application.setStyle("Fusion")
    application.setFont(QFont("Segoe UI", 10))
    _apply_dark_palette(application)
    window = InstallerWindow(_resource("payload", "payload.zip"))
    window.show()
    application.exec()


if __name__ == "__main__":
    main()
