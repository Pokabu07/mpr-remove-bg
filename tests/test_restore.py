from PIL import Image
import pytest

from white_background_batch.processor import BLACK, WHITE
from white_background_batch.processing import save_cutout
from white_background_batch.restore import RestoreEditor, restore_pixels


def make_editor() -> RestoreEditor:
    cutout = Image.new("RGBA", (40, 20), (10, 20, 30, 0))
    cutout.paste((10, 20, 30, 255), (0, 0, 20, 20))
    source = Image.new("RGBA", (40, 20), (200, 100, 50, 255))
    return RestoreEditor(cutout, source)


def test_restore_pixels_brings_back_source_only_inside_mask():
    cutout = Image.new("RGBA", (2, 1), (0, 0, 0, 0))
    source = Image.new("RGBA", (2, 1), (200, 100, 50, 255))
    mask = Image.new("L", (2, 1))
    mask.putpixel((1, 0), 255)

    restored = restore_pixels(cutout, source, mask)

    assert restored.getpixel((0, 0))[3] == 0
    assert restored.getpixel((1, 0)) == (200, 100, 50, 255)


def test_editor_without_strokes_returns_original_cutout():
    editor = make_editor()

    result = editor.full_resolution_cutout()

    assert not editor.has_edits
    assert result.tobytes() == editor.cutout_full.tobytes()


def test_stroke_restores_pixels_at_full_resolution_and_reset_clears_them():
    editor = make_editor()
    original = editor.full_resolution_cutout().tobytes()

    editor.stroke_to(0.9, 0.5, 0.05, True)
    editor.end_stroke()
    restored = editor.full_resolution_cutout()

    assert editor.has_edits
    assert restored.getpixel((36, 10)) == (200, 100, 50, 255)
    assert restored.tobytes() != original

    editor.reset()
    assert not editor.has_edits
    assert editor.full_resolution_cutout().tobytes() == original


def test_erase_stroke_makes_pixels_transparent_and_restore_undoes_it():
    editor = make_editor()
    assert editor.full_resolution_cutout().getpixel((5, 10))[3] == 255

    editor.stroke_to(0.125, 0.5, 0.05, True, erase=True)
    editor.end_stroke()
    erased = editor.full_resolution_cutout()
    assert erased.getpixel((5, 10))[3] == 0
    assert erased.getpixel((5, 10))[:3] == (10, 20, 30)

    editor.stroke_to(0.125, 0.5, 0.05, True, erase=False)
    editor.end_stroke()
    restored_again = editor.full_resolution_cutout()
    assert restored_again.getpixel((5, 10)) == (200, 100, 50, 255)


def test_undo_takes_back_one_whole_stroke_at_a_time():
    editor = make_editor()
    original = editor.full_resolution_cutout().tobytes()
    assert not editor.can_undo

    for x in (0.7, 0.8, 0.9):  # first stroke: several points
        editor.stroke_to(x, 0.5, 0.05, x == 0.7)
    editor.end_stroke()
    after_first = editor.full_resolution_cutout().tobytes()
    editor.stroke_to(0.9, 0.2, 0.05, True, erase=True)
    editor.end_stroke()

    assert editor.undo()
    assert editor.full_resolution_cutout().tobytes() == after_first
    assert editor.undo()
    assert editor.full_resolution_cutout().tobytes() == original
    assert not editor.has_edits
    assert not editor.can_undo
    assert editor.undo() is False


def test_reset_can_be_undone():
    editor = make_editor()
    editor.stroke_to(0.9, 0.5, 0.05, True)
    editor.end_stroke()
    edited = editor.full_resolution_cutout().tobytes()

    editor.reset()
    assert not editor.has_edits
    assert editor.undo()

    assert editor.has_edits
    assert editor.full_resolution_cutout().tobytes() == edited


def test_undo_history_is_limited():
    from white_background_batch.restore import UNDO_STEPS

    editor = make_editor()
    for _ in range(UNDO_STEPS + 10):
        editor.stroke_to(0.9, 0.5, 0.02, True)
        editor.end_stroke()

    undone = 0
    while editor.undo():
        undone += 1

    assert undone == UNDO_STEPS


def test_erase_preview_and_save_keep_erased_area_transparent(tmp_path):
    editor = make_editor()
    editor.stroke_to(0.125, 0.5, 0.05, True, erase=True)
    editor.end_stroke()

    assert editor.preview_image().mode == "RGB"
    saved = save_cutout(editor.full_resolution_cutout(), tmp_path / "photo.jpg", tmp_path, "PNG", None, False, 0, 90)
    assert Image.open(saved).getpixel((5, 10))[3] == 0

    editor = make_editor()
    editor.background_color = None
    assert editor.preview_image().mode == "RGBA"

    editor.background_color = WHITE
    assert editor.preview_image().mode == "RGB"


def test_save_cutout_writes_new_file_each_time(tmp_path):
    cutout = Image.new("RGBA", (10, 10), (10, 20, 30, 255))
    source = tmp_path / "photo.jpg"
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    existing = output_dir / "photo_white.png"
    existing.write_bytes(b"keep")

    first = save_cutout(cutout, source, output_dir, "PNG", WHITE)
    second = save_cutout(cutout, source, output_dir, "PNG", WHITE)

    assert first.name == "photo_white_2.png"
    assert second.name == "photo_white_3.png"
    assert first.parent == output_dir.resolve()
    assert second.parent == output_dir.resolve()
    assert first.exists() and second.exists()
    assert existing.read_bytes() == b"keep"


def test_save_cutout_rejects_jpeg_with_transparent_background(tmp_path):
    cutout = Image.new("RGBA", (4, 4), (10, 20, 30, 255))

    with pytest.raises(ValueError):
        save_cutout(cutout, tmp_path / "photo.jpg", tmp_path / "out", "JPEG", None)

    assert not (tmp_path / "out").exists()


def test_save_cutout_black_background_name(tmp_path):
    cutout = Image.new("RGBA", (4, 4), (10, 20, 30, 255))

    saved = save_cutout(cutout, tmp_path / "photo.png", tmp_path, "PNG", BLACK)

    assert saved.name == "photo_black.png"
