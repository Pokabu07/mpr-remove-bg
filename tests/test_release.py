import os
import subprocess
import sys
import threading
import tomllib
from concurrent.futures import Future
from types import SimpleNamespace
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox, QPlainTextEdit, QPushButton

from white_background_batch import __version__, app_log, cloud
from white_background_batch.app import MAX_BATCH_SIZE, MainWindow
from white_background_batch.processor import WHITE
from white_background_batch.updater import UpdateInfo
from white_background_batch.worker import (
    RUNWARE_AUTHENTICATION_ERROR,
    RUNWARE_PARALLEL_REQUESTS,
    BatchWorker,
    RunwareAuthenticationError,
    _is_runware_authentication_error,
)

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_the_same_in_the_package_and_in_pyproject():
    with (ROOT / "pyproject.toml").open("rb") as file:
        assert tomllib.load(file)["project"]["version"] == __version__


def test_app_module_import_does_not_load_runware_sdk():
    code = (
        "import importlib.abc, sys\n"
        "class BlockRunware(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, fullname, path=None, target=None):\n"
        "        if fullname == 'runware' or fullname.startswith('runware.'):\n"
        "            raise AssertionError('Runware SDK imported during UI startup')\n"
        "sys.meta_path.insert(0, BlockRunware())\n"
        "import white_background_batch.app\n"
    )
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        filter(None, (str(ROOT / "src"), env.get("PYTHONPATH", "")))
    )
    subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


def test_background_startup_does_not_preload_local_model(monkeypatch):
    QApplication.instance() or QApplication([])
    window = MainWindow()
    started = []
    for method_name in (
        "preload_runware_sdk",
        "start_runware_status_monitor",
        "preload_model",
        "check_for_updates",
    ):
        monkeypatch.setattr(window, method_name, lambda name=method_name: started.append(name))

    window.start_background_tasks()

    assert started == [
        "preload_runware_sdk",
        "start_runware_status_monitor",
        "check_for_updates",
    ]


def test_window_title_and_footer_show_the_version():
    QApplication.instance() or QApplication([])
    window = MainWindow()

    assert __version__ in window.windowTitle()
    assert f"v{__version__}" in window.version_label.text()


@pytest.mark.parametrize(
    ("choice", "should_start_update"),
    [
        (QMessageBox.StandardButton.Yes, True),
        (QMessageBox.StandardButton.No, False),
    ],
)
def test_available_update_is_prompted_at_startup(choice, should_start_update, monkeypatch):
    QApplication.instance() or QApplication([])
    window = MainWindow()
    prompts = []
    starts = []

    def prompt(*args):
        prompts.append(args)
        return choice

    monkeypatch.setattr(QMessageBox, "question", prompt)
    monkeypatch.setattr(window, "open_update_page", lambda: starts.append(True))
    window.on_update_found(UpdateInfo(version="1.3.4", url="https://example.test/update.zip"))
    window._update_blink_timer.stop()

    assert prompts
    assert prompts[0][1] == "Update beschikbaar"
    assert "1.3.4" in prompts[0][2]
    assert (len(starts) == 1) is should_start_update
    assert "1.3.4" in window.update_label.text()


@pytest.mark.parametrize(
    ("choice", "should_open_zip"),
    [
        (QMessageBox.StandardButton.Yes, True),
        (QMessageBox.StandardButton.No, False),
    ],
)
def test_failed_automatic_update_offers_manual_zip_download(choice, should_open_zip, monkeypatch):
    import white_background_batch.app as app_module

    QApplication.instance() or QApplication([])
    window = MainWindow()
    window._update_info = UpdateInfo(version="1.3.7", url="https://example.test/update.zip")
    prompts = []
    opened_urls = []

    def prompt(*args):
        prompts.append(args)
        return choice

    monkeypatch.setattr(QMessageBox, "question", prompt)
    monkeypatch.setattr(
        app_module,
        "QDesktopServices",
        SimpleNamespace(openUrl=lambda url: opened_urls.append(url.toString()) or True),
    )

    window.on_update_failed("network error")

    assert prompts
    assert prompts[0][1] == "Automatische update mislukt"
    assert "1.3.7" in prompts[0][2]
    assert "network error" in prompts[0][2]
    assert opened_urls == (["https://example.test/update.zip"] if should_open_zip else [])
    if should_open_zip:
        assert "browser" in window.update_label.text()
    else:
        assert "mislukt" in window.update_label.text()


def test_version_click_shows_current_release_in_recent_updates(monkeypatch):
    QApplication.instance() or QApplication([])
    window = MainWindow()
    messages = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: messages.append(args[2]))

    window.show_recent_updates()

    assert messages
    assert messages[0].startswith(f"Versie {__version__}\n")
    assert "uitvoermap" in messages[0]
    assert "drie controles achter elkaar mislukken" in messages[0]
    assert "Runware verwerkt maximaal vijf afbeeldingen tegelijk" in messages[0]
    assert "volledige update automatisch" in messages[0]
    assert "Versie 1.3.5" in messages[0]
    assert "Versie 1.3.4" not in messages[0]


def test_queue_accepts_one_hundred_photos_and_no_more(tmp_path):
    QApplication.instance() or QApplication([])
    window = MainWindow()
    photos = []
    for number in range(MAX_BATCH_SIZE + 1):
        path = tmp_path / f"photo{number:03d}.png"
        Image.new("RGB", (2, 2)).save(path)
        photos.append(path)

    window.add_images(photos)

    assert MAX_BATCH_SIZE == 100
    assert window.image_list.count() == 100
    assert window.queue_count.text() == "100 / 100"
    assert "100" in window.status.text()


def test_batch_removes_exact_pixel_duplicates_before_processing(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    window = MainWindow()
    window.output_path.setText(str(tmp_path / "output"))
    monkeypatch.setattr(window, "_warm_up_cloud_if_needed", lambda: None)
    messages = []
    monkeypatch.setattr(QMessageBox, "information", lambda *args: messages.append(args[2]))

    original = tmp_path / "photo.png"
    duplicate = tmp_path / "photo-copy.bmp"
    distinct = tmp_path / "another-photo.png"
    Image.new("RGB", (4, 4), (255, 0, 0)).save(original)
    Image.new("RGB", (4, 4), (255, 0, 0)).save(duplicate)
    Image.new("RGB", (4, 4), (0, 255, 0)).save(distinct)
    window.add_images([original, duplicate, distinct])

    class SignalStub:
        def connect(self, _callback):
            pass

    class WorkerStub:
        def __init__(self, sources, *_args, **_kwargs):
            self.sources = sources
            self.output_dir = _args[0]
            self.state_changed = SignalStub()
            self.model_progress = SignalStub()
            self.item_started = SignalStub()
            self.item_finished = SignalStub()
            self.progress_changed = SignalStub()
            self.cloud_cost = SignalStub()
            self.batch_finished = SignalStub()
            self.started = False

        def start(self):
            self.started = True

    monkeypatch.setattr("white_background_batch.app.BatchWorker", WorkerStub)

    window.start_batch()

    assert window.worker.sources == [original, distinct]
    assert window.worker.output_dir == (tmp_path / "output").resolve()
    assert window.worker.started
    assert window.image_list.count() == 2
    assert window.queue_count.text() == "2 / 100"
    assert len(messages) == 1
    assert "1 foto met identieke beeldpixels" in messages[0]
    assert "uit de wachtrij verwijderd" in messages[0]
    assert original.exists() and duplicate.exists()


@pytest.fixture
def clean_logging(monkeypatch):
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    handlers = list(app_log.log.handlers)
    yield
    for handler in list(app_log.log.handlers):
        if handler not in handlers:
            handler.close()
            app_log.log.removeHandler(handler)


def test_failed_photos_are_written_to_the_log(tmp_path, monkeypatch, clean_logging):
    folder = app_log.setup_logging("9.9.9", tmp_path / "logs")
    source = tmp_path / "kapot.png"
    Image.new("RGB", (4, 4)).save(source)

    def boom(path, remover, auto_orient=False):
        assert auto_orient is False
        raise RuntimeError("serverfout")

    monkeypatch.setattr(cloud, "get_remover", lambda: object())
    monkeypatch.setattr(cloud, "request_mask", boom)
    cutouts = tmp_path / "cutouts"
    cutouts.mkdir()
    worker = BatchWorker([source], tmp_path / "out", "PNG", cutouts, WHITE, use_cloud=True)
    worker.run()
    for handler in app_log.log.handlers:
        handler.flush()

    text = (folder / app_log.LOG_FILE_NAME).read_text(encoding="utf-8")
    assert "Start MPR Remove BG 9.9.9" in text
    assert "Batch gestart: 1 foto's | cloud" in text
    assert "Foto mislukt (kapot.png): serverfout" in text
    assert "RuntimeError" in text  # traceback is included
    assert "Batch klaar: 0 verwerkt, 1 mislukt" in text


def test_support_log_preview_redacts_credentials_user_paths_and_photo_names(tmp_path):
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / f"{app_log.LOG_FILE_NAME}.1").write_text(
        "RUNWARE_API_KEY=secret-value\nRunware request submitted for private-photo.png\n",
        encoding="utf-8",
    )
    (log_dir / app_log.LOG_FILE_NAME).write_text(
        'Authorization: Bearer abc123\n'
        'Foto mislukt (private-photo.png): fout in "C:\\Users\\Alice\\Pictures\\private-photo.png"\n',
        encoding="utf-8",
    )

    preview = app_log.support_log_text(log_dir)

    assert preview.index(f"{app_log.LOG_FILE_NAME}.1") < preview.index(f"--- {app_log.LOG_FILE_NAME} ---")
    assert "secret-value" not in preview
    assert "abc123" not in preview
    assert "Alice" not in preview
    assert "private-photo.png" not in preview
    assert "[REDACTED]" in preview
    assert "[USER_PATH]" in preview
    assert "[FILENAME]" in preview


def test_support_log_preview_is_empty_when_no_logs_exist(tmp_path):
    assert app_log.support_log_text(tmp_path) == ""


def test_support_log_export_saves_only_after_preview_review(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    window = MainWindow()
    destination = tmp_path / "support-log.txt"
    monkeypatch.setattr("white_background_batch.app.support_log_text", lambda: "redacted preview")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(destination), ""))
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)

    def review_and_save(dialog):
        preview = dialog.findChild(QPlainTextEdit)
        assert preview is not None
        assert preview.toPlainText() == "redacted preview"
        assert not preview.isReadOnly()
        dialog.findChildren(QPushButton)[0].click()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", review_and_save)

    window.export_support_log()

    assert destination.read_text(encoding="utf-8") == "redacted preview"


def test_uncaught_exceptions_are_logged(tmp_path, clean_logging, capsys):
    folder = app_log.setup_logging("1.0.0", tmp_path / "logs")

    sys.excepthook(ValueError, ValueError("onverwacht"), None)
    for handler in app_log.log.handlers:
        handler.flush()

    text = (folder / app_log.LOG_FILE_NAME).read_text(encoding="utf-8")
    assert "Onverwachte fout" in text
    assert "ValueError: onverwacht" in text


def test_logging_is_skipped_quietly_when_the_folder_cannot_be_written(tmp_path, clean_logging):
    blocker = tmp_path / "bestand"
    blocker.write_text("geen map")

    assert app_log.setup_logging("1.0.0", blocker / "logs") is None


def test_runware_authentication_failures_are_classified():
    assert _is_runware_authentication_error(ConnectionError("Invalid API key"))
    assert _is_runware_authentication_error(
        RuntimeError("Runware rejected request",)
    ) is False
    error = SimpleNamespace(error_data={"statusCode": 403, "message": "Forbidden"})
    assert _is_runware_authentication_error(error)


def test_runware_authentication_failure_cancels_queued_photos(tmp_path, monkeypatch):
    executors = []

    class ControlledExecutor:
        def __init__(self, max_workers):
            self.futures = []
            executors.append(self)

        def submit(self, *args, **kwargs):
            future = Future()
            if not self.futures:
                future.set_exception(RunwareAuthenticationError(RUNWARE_AUTHENTICATION_ERROR))
            self.futures.append(future)
            return future

        def shutdown(self, wait=False, cancel_futures=False):
            assert cancel_futures

    monkeypatch.setattr("white_background_batch.worker.ThreadPoolExecutor", ControlledExecutor)
    sources = []
    for index in range(4):
        source = tmp_path / f"photo{index}.png"
        Image.new("RGB", (2, 2)).save(source)
        sources.append(source)
    cutouts = tmp_path / "cutouts"
    cutouts.mkdir()
    worker = BatchWorker(sources, tmp_path / "out", "PNG", cutouts, WHITE, model_key="briefnet_general")
    results = []
    batches = []
    worker.item_finished.connect(lambda *args: results.append(args))
    worker.batch_finished.connect(lambda *args: batches.append(args))

    worker.run()

    assert worker.runware_authentication_error == RUNWARE_AUTHENTICATION_ERROR
    assert [result[3] for result in results] == [
        RUNWARE_AUTHENTICATION_ERROR,
        *[f"Niet verwerkt: {RUNWARE_AUTHENTICATION_ERROR}" for _ in sources[1:]],
    ]
    assert len(executors) == 1
    assert all(future.cancelled() for future in executors[0].futures[1:])
    assert batches == [(0, len(sources))]


def test_runware_batch_processes_five_photos_concurrently(tmp_path, monkeypatch):
    barrier = threading.Barrier(RUNWARE_PARALLEL_REQUESTS, timeout=10)
    active = 0
    peak = 0
    started = 0
    lock = threading.Lock()

    def fake_remove(source, model_key=None, auto_orient=False):
        assert auto_orient is False
        nonlocal active, peak, started
        with lock:
            started += 1
            wait_for_first_group = started <= RUNWARE_PARALLEL_REQUESTS
            active += 1
            peak = max(peak, active)
        try:
            if wait_for_first_group:
                barrier.wait()
            return Image.new("RGBA", (4, 4), (0, 0, 255, 255))
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr("white_background_batch.worker.remove_to_cutout_runware", fake_remove)
    sources = []
    for index in range(6):
        source = tmp_path / f"photo{index}.png"
        Image.new("RGB", (4, 4)).save(source)
        sources.append(source)
    cutouts = tmp_path / "cutouts"
    cutouts.mkdir()
    worker = BatchWorker(sources, tmp_path / "out", "PNG", cutouts, WHITE, model_key="briefnet_general")
    batches = []
    worker.batch_finished.connect(lambda *args: batches.append(args))

    worker.run()

    assert peak == RUNWARE_PARALLEL_REQUESTS
    assert len(list((tmp_path / "out").glob("*.png"))) == len(sources)
    assert batches == [(len(sources), 0)]


def test_batch_finished_explains_runware_credential_rejection(monkeypatch):
    QApplication.instance() or QApplication([])
    window = MainWindow()
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))
    window.worker = SimpleNamespace(runware_authentication_error=RUNWARE_AUTHENTICATION_ERROR)

    window.on_batch_finished(0, 3)

    assert "Runware-sleutel afgewezen" in window.status.text()
    assert warnings
    assert "vervang deze" in warnings[0][2]


def test_runware_not_processed_photo_is_marked_skipped(tmp_path):
    QApplication.instance() or QApplication([])
    window = MainWindow()
    photo = tmp_path / "photo.png"
    Image.new("RGB", (2, 2)).save(photo)
    window.add_images([photo])

    window.on_item_finished(0, "", "", "Niet verwerkt: Runware-sleutel afgewezen")

    assert "Overgeslagen" in window.image_list.item(0).text()
    assert "Niet verwerkt" in window.image_list.item(0).toolTip()
