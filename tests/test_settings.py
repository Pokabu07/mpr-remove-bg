from PySide6.QtWidgets import QApplication, QMessageBox

from white_background_batch.app import MainWindow
from white_background_batch.processor import BLACK


def _window() -> MainWindow:
    QApplication.instance() or QApplication([])
    return MainWindow()


def test_settings_are_remembered_for_the_next_start(tmp_path):
    first = _window()
    first.output_path.setText(str(tmp_path / "klaar"))
    first.background_choice.setCurrentData(BLACK)
    first.format_choice.setCurrentData("PNG")
    first.auto_crop_choice.setChecked(True)
    first.auto_orient_choice.setChecked(True)
    first.quality_slider.setValue(75)
    first.apply_theme("light")

    second = _window()

    assert second.output_path.text() == str(tmp_path / "klaar")
    assert second.background_choice.currentData() == BLACK
    assert second.format_choice.currentData() == "PNG"
    assert second.auto_crop_choice.isChecked() is True
    assert second.auto_orient_choice.isChecked() is True
    assert second.quality_slider.value() == 75
    assert second.theme_name == "light"


def test_transparent_background_is_remembered_with_png(tmp_path):
    first = _window()
    first.background_choice.setCurrentData(None)

    second = _window()

    assert second.background_choice.currentData() is None
    assert second.format_choice.currentData() == "PNG"


def test_first_start_uses_the_defaults():
    window = _window()

    assert window.auto_crop_choice.isChecked() is False
    assert window.auto_orient_choice.isChecked() is False
    assert window.quality_slider.value() == 92
    assert window.theme_name == "dark"


def test_queue_empty_state_and_actions_follow_the_queue(tmp_path):
    window = _window()

    assert not window.queue_empty.isHidden()
    assert not window.remove_button.isEnabled()
    assert not window.clear_button.isEnabled()

    window.add_images([tmp_path / "product.jpg"])

    assert window.queue_empty.isHidden()
    assert window.remove_button.isEnabled()
    assert window.clear_button.isEnabled()

    window.clear_queue()

    assert not window.queue_empty.isHidden()
    assert not window.remove_button.isEnabled()
    assert not window.clear_button.isEnabled()


def test_cloud_choice_is_never_remembered(monkeypatch):
    monkeypatch.setattr("white_background_batch.app.local_only_ram_gib", lambda: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr("white_background_batch.cloud.warm_up", lambda: None)
    first = _window()
    first.cloud_choice.setChecked(True)
    assert first.cloud_choice.isChecked() is True

    second = _window()

    assert second.cloud_choice.isChecked() is False
    assert not any("cloud" in key.lower() for key in second._settings.allKeys())
