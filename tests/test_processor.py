from PySide6.QtWidgets import QApplication
from PIL import Image
import pytest

from white_background_batch.app import MainWindow
from white_background_batch.processor import (
    BLACK,
    clean_alpha_mask,
    composite_on_background,
    composite_on_white,
    crop_to_foreground,
)
from white_background_batch.processing import make_preview, process_file


def test_composite_uses_pure_white_for_transparent_background():
    cutout = Image.new("RGBA", (3, 1), (15, 40, 90, 0))
    cutout.putpixel((1, 0), (20, 80, 140, 255))

    result = composite_on_white(cutout)

    assert result.mode == "RGB"
    assert result.getpixel((0, 0)) == (255, 255, 255)
    assert result.getpixel((1, 0)) == (20, 80, 140)


def test_composite_supports_black_and_transparent_backgrounds():
    cutout = Image.new("RGBA", (2, 1), (20, 80, 140, 255))
    cutout.putalpha(Image.new("L", (2, 1)))
    cutout.putpixel((1, 0), (20, 80, 140, 255))

    black_result = composite_on_background(cutout, BLACK)
    transparent_result = composite_on_background(cutout, None)

    assert black_result.mode == "RGB"
    assert black_result.getpixel((0, 0)) == (0, 0, 0)
    assert black_result.getpixel((1, 0)) == (20, 80, 140)
    assert transparent_result.mode == "RGBA"
    assert transparent_result.getpixel((0, 0))[3] == 0
    assert transparent_result.getpixel((1, 0))[3] == 255


def test_auto_crop_trims_transparent_margin_with_small_safety_border():
    cutout = Image.new("RGBA", (100, 80), (20, 80, 140, 0))
    for x in range(40, 61):
        for y in range(30, 51):
            cutout.putpixel((x, y), (20, 80, 140, 255))

    cropped = crop_to_foreground(cutout)

    assert cropped.size == (25, 25)
    assert cropped.getpixel((1, 1))[3] == 0
    assert cropped.getpixel((2, 2))[3] == 255


def test_shadow_cutoff_removes_faint_alpha_but_keeps_foreground():
    mask = Image.new("L", (3, 1))
    mask.putdata([40, 128, 255])

    cleaned = clean_alpha_mask(mask, shadow_cutoff=72)

    assert list(cleaned.getdata()) == [0, 78, 255]


def test_shadow_cutoff_rejects_invalid_values():
    with pytest.raises(ValueError):
        clean_alpha_mask(Image.new("L", (1, 1)), shadow_cutoff=255)


def test_process_file_saves_white_jpeg_without_overwriting(tmp_path):
    source_path = tmp_path / "part.png"
    output_dir = tmp_path / "output"
    Image.new("RGB", (2, 1), (25, 55, 95)).save(source_path)

    def fake_remove(image, session, **kwargs):
        result = image.copy()
        result.putalpha(Image.new("L", image.size, 255))
        return result

    first_output = process_file(source_path, output_dir, object(), "JPEG", fake_remove)
    second_output = process_file(source_path, output_dir, object(), "JPEG", fake_remove)

    assert source_path.exists()
    assert first_output.name == "part_white.jpg"
    assert second_output.name == "part_white_2.jpg"
    with Image.open(first_output) as result:
        assert result.mode == "RGB"
        assert all(abs(actual - expected) <= 8 for actual, expected in zip(result.getpixel((0, 0)), (25, 55, 95)))


def test_process_file_preserves_transparency_as_png(tmp_path):
    source_path = tmp_path / "wire.png"
    Image.new("RGB", (1, 1), (20, 80, 140)).save(source_path)

    def fake_remove(image, session, **kwargs):
        image.putalpha(Image.new("L", image.size, 0))
        return image

    output_path = process_file(source_path, tmp_path / "output", object(), "PNG", fake_remove, background_color=None)

    assert output_path.name == "wire_transparent.png"
    with Image.open(output_path) as result:
        assert result.mode == "RGBA"
        assert result.getpixel((0, 0))[3] == 0


def test_process_file_applies_exif_orientation_only_when_requested(tmp_path):
    source_path = tmp_path / "oriented.jpg"
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (3, 2), (25, 55, 95)).save(source_path, exif=exif)
    observed_sizes = []

    def fake_remove(image, session, **kwargs):
        observed_sizes.append(image.size)
        result = image.copy()
        result.putalpha(Image.new("L", image.size, 255))
        return result

    unrotated = process_file(
        source_path,
        tmp_path / "unrotated",
        object(),
        "PNG",
        fake_remove,
    )
    rotated = process_file(
        source_path,
        tmp_path / "rotated",
        object(),
        "PNG",
        fake_remove,
        auto_orient=True,
    )

    assert observed_sizes == [(3, 2), (2, 3)]
    with Image.open(unrotated) as output:
        assert output.size == (3, 2)
    with Image.open(rotated) as output:
        assert output.size == (2, 3)
    assert source_path.exists()
    with Image.open(source_path) as original:
        assert original.size == (3, 2)


def test_make_preview_returns_background_composite_without_saving(tmp_path):
    source_path = tmp_path / "part.png"
    Image.new("RGB", (2, 1), (25, 55, 95)).save(source_path)

    def fake_remove(image, session, **kwargs):
        image.putalpha(Image.new("L", image.size, 0))
        image.putpixel((1, 0), (25, 55, 95, 255))
        return image

    result = make_preview(source_path, object(), fake_remove, background_color=BLACK)

    assert result.mode == "RGB"
    assert result.getpixel((0, 0)) == BLACK
    assert result.getpixel((1, 0)) == (25, 55, 95)
    assert list(tmp_path.glob("*_black.*")) == []


def test_make_preview_can_auto_crop_selected_photo(tmp_path):
    source_path = tmp_path / "part.png"
    Image.new("RGB", (100, 80), (200, 200, 200)).save(source_path)

    def fake_remove(image, session, **kwargs):
        image.putalpha(Image.new("L", image.size, 0))
        for x in range(40, 61):
            for y in range(30, 51):
                image.putpixel((x, y), (25, 55, 95, 255))
        return image

    result = make_preview(source_path, object(), fake_remove, auto_crop=True)

    assert result.size == (25, 25)


def test_transparent_background_rejects_jpeg(tmp_path):
    with pytest.raises(ValueError, match="PNG"):
        process_file(tmp_path / "unused.png", tmp_path, object(), "JPEG", background_color=None)


def test_main_window_applies_light_mode():
    app = QApplication.instance() or QApplication([])
    window = MainWindow()

    window.apply_theme("light")

    assert window.theme_name == "light"
    assert app.palette().window().color().name() == "#f3f3f3"
    assert window.theme_buttons["light"].isChecked()
    assert app is not None