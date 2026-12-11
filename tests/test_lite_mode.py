import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel, QMessageBox

from white_background_batch.app import MainWindow


def _window() -> MainWindow:
    QApplication.instance() or QApplication([])
    window = MainWindow()
    window.set_lite_mode(False)
    return window


def test_lite_mode_moves_footer_and_returns_to_full_view():
    window = _window()

    window.set_lite_mode(True)
    assert window._stack.currentWidget() is window._lite_page
    assert window._footer.parent() is not None
    assert window._lite_page.isAncestorOf(window._footer)

    window.set_lite_mode(False)
    assert not window.testAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
    assert window._stack.currentIndex() == 0
    assert not window._lite_page.isAncestorOf(window._footer)
    assert window._full_root.indexOf(window._footer) != -1


def test_lite_header_uses_theme_logo_without_removed_subtitle():
    window = _window()
    window.set_lite_mode(True)
    window.apply_theme("slightly-darker")

    assert not window.lite_logo.pixmap().isNull()
    lite_label_texts = [label.text().casefold() for label in window._lite_page.findChildren(QLabel)]
    assert not any("achtergrond wit maken" in text for text in lite_label_texts)
    assert window.model_label.text() == "Model"


def test_runware_status_label_reports_network_reachability():
    window = _window()

    assert window.runware_status_label.text() == "Runware: ONLINE"
    assert "#22c55e" in window.runware_status_label.styleSheet()

    window._on_runware_status_ready(True, "")
    assert window.runware_status_label.text() == "Runware: ONLINE"
    assert "API-sleutel" in window.runware_status_label.toolTip()

    window._on_runware_status_ready(False, "connection refused")
    assert window.runware_status_label.text() == "Runware: ONLINE"
    assert "#22c55e" in window.runware_status_label.styleSheet()
    assert "1" in window.runware_status_label.toolTip()

    window._on_runware_status_ready(False, "connection refused")
    assert window.runware_status_label.text() == "Runware: ONLINE"

    window._on_runware_status_ready(False, "connection refused")
    assert window.runware_status_label.text() == "Runware: OFFLINE"
    assert "#ef4444" in window.runware_status_label.styleSheet()
    assert "connection refused" in window.runware_status_label.toolTip()

    window._on_runware_status_ready(True, "")
    assert window.runware_status_label.text() == "Runware: ONLINE"
    assert "#22c55e" in window.runware_status_label.styleSheet()


def test_exif_orientation_option_stays_in_sync_across_modes():
    window = _window()

    window.lite_auto_orient_choice.setChecked(True)
    assert window.auto_orient_choice.isChecked()

    window.auto_orient_choice.setChecked(False)
    assert not window.lite_auto_orient_choice.isChecked()


def test_lite_mode_shows_and_changes_the_shared_output_folder(tmp_path, monkeypatch):
    window = _window()
    window.set_lite_mode(True)
    selected_folder = tmp_path / "final photos"
    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        lambda *_args: str(selected_folder),
    )

    window.choose_output_folder()

    assert Path(window.output_path.text()) == selected_folder.resolve()
    assert window.lite_output_path_label.text() == selected_folder.name
    assert window.lite_output_path_label.toolTip() == str(selected_folder.resolve())
    window._set_busy(True)
    assert not window.lite_output_choose_button.isEnabled()
    assert not window.browse_button.isEnabled()
    window._set_busy(False)


def test_lite_batch_rejects_an_output_path_that_is_a_file(tmp_path, monkeypatch):
    from PIL import Image

    window = _window()
    window.set_lite_mode(True)
    source = tmp_path / "photo.png"
    Image.new("RGB", (4, 4), "red").save(source)
    blocking_file = tmp_path / "not-a-folder"
    blocking_file.write_text("not a folder", encoding="utf-8")
    window.output_path.setText(str(blocking_file))
    window.add_images([source])
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: warnings.append(args))

    window.start_batch()

    assert window.worker is None
    assert not window._busy
    assert warnings
    assert warnings[0][1] == "Uitvoermap niet beschikbaar"
    assert str(blocking_file) in warnings[0][2]


def test_image_preview_applies_exif_orientation_only_when_enabled(tmp_path):
    from PIL import Image

    source = tmp_path / "oriented.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (30, 20), (25, 55, 95)).save(source, exif=exif)
    window = _window()
    preview = QLabel()
    preview.setFixedSize(180, 180)

    window._show_image(preview, source, auto_orient=False)
    unrotated_size = preview.pixmap().size()
    window._show_image(preview, source, auto_orient=True)
    rotated_size = preview.pixmap().size()

    assert unrotated_size.width() > unrotated_size.height()
    assert rotated_size.height() > rotated_size.width()


def test_lite_engine_choices_exclude_cloud_and_select_supported_engines():
    window = _window()

    assert [window.lite_engine.itemText(index) for index in range(window.lite_engine.count())] == [
        "Lokaal",
        "Runware",
    ]
    assert window.cloud_choice.isHidden()
    window.model_choice.setCurrentIndex(window.model_choice.findData("rembg_local"))
    window._on_lite_engine_chosen(0)
    assert not window.cloud_choice.isChecked()
    assert window.model_choice.currentData() == "rembg_local"
    assert window.lite_engine.currentText() == "Lokaal"

    window._on_lite_engine_chosen(1)
    assert not window.cloud_choice.isChecked()
    assert window.model_choice.currentData() != "rembg_local"
    assert window.lite_engine.currentText() == "Runware"


def test_lite_list_shows_added_photos(tmp_path):
    from PIL import Image

    window = _window()
    window.set_lite_mode(True)
    assert window.lite_drop.isHidden() is False
    assert window.lite_list.isHidden()

    paths = []
    for name in ("a.png", "b.png"):
        path = tmp_path / name
        Image.new("RGB", (40, 30), "red").save(path)
        paths.append(path)
    window.add_images(paths)

    assert window.lite_list.count() == 2
    assert window.lite_drop.isHidden()
    assert not window.lite_list.isHidden()
    assert "a.png" in window.lite_list.item(0).text()
    assert not window.lite_list.item(0).icon().isNull()

    result = tmp_path / "a_white.png"
    Image.new("RGB", (40, 30), "white").save(result)
    window.on_item_finished(0, str(result), "", "")
    assert window.lite_list.item(0).data(Qt.ItemDataRole.UserRole + 1) == str(result)
    assert "Verwerkt" in window.lite_list.item(0).text()

    window.clear_queue()
    assert window.lite_list.count() == 0
    assert not window.lite_drop.isHidden()


def test_lite_queue_removes_selected_photo_and_can_clear_all(tmp_path):
    from PIL import Image

    window = _window()
    window.set_lite_mode(True)
    paths = []
    for name in ("a.png", "b.png", "c.png"):
        path = tmp_path / name
        Image.new("RGB", (40, 30), "red").save(path)
        paths.append(path)
    window.add_images(paths)

    window.lite_list.setCurrentRow(-1)
    assert not window.lite_remove_button.isEnabled()
    window.lite_list.setCurrentRow(1)
    assert window.image_list.currentRow() == 1
    assert window.lite_remove_button.isEnabled()
    window.lite_remove_button.click()

    assert window.image_list.count() == 2
    assert window.lite_list.count() == 2
    assert [window.image_list.item(row).data(Qt.ItemDataRole.UserRole) for row in range(2)] == [
        str(paths[0]),
        str(paths[2]),
    ]
    assert window.lite_list.currentRow() == 1

    window.lite_clear_button.click()
    assert window.image_list.count() == 0
    assert window.lite_list.count() == 0
    assert window.lite_remove_button.isHidden()
    assert window.lite_clear_button.isHidden()
    assert not window.lite_drop.isHidden()
