import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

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


def test_lite_engine_choice_drives_full_view_settings(monkeypatch):
    import white_background_batch.app as app_module
    from PySide6.QtWidgets import QMessageBox

    # Stub the modal cloud confirmation so the test does not block on a dialog.
    monkeypatch.setattr(app_module, "local_only_ram_gib", lambda: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No)
    window = _window()

    window.lite_engine.setCurrentIndex(1)
    window._on_lite_engine_chosen(1)
    assert not window.cloud_choice.isChecked()

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    window.cloud_choice.setChecked(True)
    window._sync_lite_engine()
    assert window.lite_engine.currentText() == "Cloud"

    window.cloud_choice.setChecked(False)
    window.model_choice.setCurrentIndex(window.model_choice.findData("rembg_local"))
    window._on_lite_engine_chosen(0)
    assert not window.cloud_choice.isChecked()
    assert window.model_choice.currentData() == "rembg_local"
    assert window.lite_engine.currentText() == "Lokaal"

    window._on_lite_engine_chosen(2)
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
