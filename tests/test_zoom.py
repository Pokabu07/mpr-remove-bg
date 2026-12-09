from PIL import Image
from PySide6.QtCore import QPoint, QPointF
from PySide6.QtWidgets import QApplication

from white_background_batch.app import MainWindow


def _open_window(tmp_path):
    app = QApplication.instance() or QApplication([])
    source = tmp_path / "photo.png"
    Image.new("RGB", (400, 300), (30, 120, 200)).save(source)
    cutout = tmp_path / "cutout.png"
    Image.new("RGBA", (400, 300), (30, 120, 200, 255)).save(cutout)
    window = MainWindow()
    window.show()
    app.processEvents()
    window._open_editor(source, cutout)
    app.processEvents()
    window.brush_button.setChecked(True)
    return app, window


def _pin_mouse_to_viewport_point(window, x, y):
    """Pretend the real mouse stays at a fixed spot of the preview while the image moves."""
    label = window.result_preview[1]
    viewport = window.result_scroll.viewport()
    label.underMouse = lambda: True
    label.cursor_position = lambda: QPointF(label.mapFrom(viewport, QPoint(x, y)))
    return label


def test_zoom_keeps_the_image_point_under_the_mouse(tmp_path):
    app, window = _open_window(tmp_path)
    viewport = window.result_scroll.viewport()
    label = _pin_mouse_to_viewport_point(window, int(viewport.width() * 0.7), int(viewport.height() * 0.3))
    # The first steps can be limited by the image edge (it does not fill the view at 100%), so start from 150%.
    for _ in range(2):
        window._on_zoom_step(1)
        app.processEvents()
    before = label.anchor_point()
    assert before is not None

    for _ in range(4):
        window._on_zoom_step(1)
        app.processEvents()

    after = label.anchor_point()
    assert window._zoom == 250
    assert abs(after[0] - before[0]) < 0.02
    assert abs(after[1] - before[1]) < 0.02


def test_brush_circle_stays_on_the_mouse_after_zooming_and_scrolling(tmp_path):
    app, window = _open_window(tmp_path)
    viewport = window.result_scroll.viewport()
    label = _pin_mouse_to_viewport_point(window, int(viewport.width() * 0.5), int(viewport.height() * 0.5))
    label.refresh_hover()

    window._on_zoom_step(1)
    window._on_zoom_step(1)
    app.processEvents()
    assert label._hover is not None
    assert (label._hover - label.cursor_position()).manhattanLength() < 1

    window.result_scroll.verticalScrollBar().setValue(window.result_scroll.verticalScrollBar().maximum())
    app.processEvents()
    assert label._hover is not None
    assert (label._hover - label.cursor_position()).manhattanLength() < 1


def test_undo_button_and_shortcut_take_back_the_latest_stroke(tmp_path):
    app, window = _open_window(tmp_path)
    assert window.undo_button.isEnabled() is False

    window._on_stroke_point(0.5, 0.5, True, False)
    window._on_stroke_finished()
    assert window.undo_button.isEnabled() is True
    assert window.brush_reset_button.isEnabled() is True

    window.undo_button.click()

    assert window.undo_button.isEnabled() is False
    assert window.brush_reset_button.isEnabled() is False


def test_undo_in_the_output_folder_field_undoes_text_not_strokes(tmp_path):
    app, window = _open_window(tmp_path)
    window._on_stroke_point(0.5, 0.5, True, False)
    window._on_stroke_finished()
    window.output_path.setFocus()
    window.output_path.setText("abc")
    window.output_path.insert("def")
    app.processEvents()

    window._undo_stroke()

    assert window._editor.can_undo is True
    assert window.output_path.text() == "abc"


def _mouse(kind, button, local, global_pos):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QMouseEvent

    buttons = button if kind != QEvent.Type.MouseButtonRelease else Qt.MouseButton.NoButton
    return QMouseEvent(kind, QPointF(*local), QPointF(*global_pos), button, buttons, Qt.KeyboardModifier.NoModifier)


def test_middle_mouse_drag_pans_the_zoomed_preview_even_with_the_brush_active(tmp_path):
    from PySide6.QtCore import QEvent, Qt

    app, window = _open_window(tmp_path)
    for _ in range(4):
        window._on_zoom_step(1)
        app.processEvents()
    label = window.result_preview[1]
    horizontal = window.result_scroll.horizontalScrollBar()
    horizontal.setValue(horizontal.maximum())
    before = horizontal.value()
    assert window.brush_button.isChecked() and before > 20

    label.mousePressEvent(_mouse(QEvent.Type.MouseButtonPress, Qt.MouseButton.MiddleButton, (50, 50), (500, 400)))
    label.mouseMoveEvent(_mouse(QEvent.Type.MouseMove, Qt.MouseButton.MiddleButton, (50, 50), (520, 400)))
    label.mouseReleaseEvent(_mouse(QEvent.Type.MouseButtonRelease, Qt.MouseButton.MiddleButton, (50, 50), (520, 400)))

    assert horizontal.value() == before - 20
    assert window._editor.can_undo is False  # panning never paints


def test_left_drag_pans_when_no_brush_is_active(tmp_path):
    from PySide6.QtCore import QEvent, Qt

    app, window = _open_window(tmp_path)
    window.brush_mode_group.setExclusive(False)
    window.brush_button.setChecked(False)
    window.brush_mode_group.setExclusive(True)
    assert window.result_preview[1].brush_enabled is False
    for _ in range(4):
        window._on_zoom_step(1)
        app.processEvents()
    label = window.result_preview[1]
    vertical = window.result_scroll.verticalScrollBar()
    vertical.setValue(vertical.maximum())
    before = vertical.value()

    label.mousePressEvent(_mouse(QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton, (50, 50), (500, 400)))
    label.mouseMoveEvent(_mouse(QEvent.Type.MouseMove, Qt.MouseButton.LeftButton, (50, 50), (500, 430)))
    label.mouseReleaseEvent(_mouse(QEvent.Type.MouseButtonRelease, Qt.MouseButton.LeftButton, (50, 50), (500, 430)))

    assert vertical.value() == before - 30
