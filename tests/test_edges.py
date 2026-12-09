from PIL import Image, ImageChops

from white_background_batch.processing import cutout_from_mask, remove_to_cutout
from white_background_batch.processor import BLACK, clean_alpha_mask, composite_on_background


def _half_covered_gray_photo():
    source = Image.new("RGB", (1, 1), (200, 200, 200)).convert("RGBA")
    mask = Image.new("L", (1, 1), 128)
    return source, mask


def test_cutout_keeps_the_photo_colours_and_only_sets_the_alpha():
    source, mask = _half_covered_gray_photo()

    cutout = cutout_from_mask(source, mask)

    assert cutout.getpixel((0, 0)) == (200, 200, 200, 128)


def test_soft_edge_blends_exactly_with_the_background():
    source, mask = _half_covered_gray_photo()
    cutout = cutout_from_mask(source, mask)

    on_white = composite_on_background(cutout)
    on_black = composite_on_background(cutout, BLACK)

    # The shadow filter lowers faint alpha slightly; the blend itself must then be exact.
    alpha = clean_alpha_mask(Image.new("L", (1, 1), 128)).getpixel((0, 0)) / 255
    assert abs(on_white.getpixel((0, 0))[0] - (200 * alpha + 255 * (1 - alpha))) <= 1
    assert abs(on_black.getpixel((0, 0))[0] - 200 * alpha) <= 1


def test_a_source_that_is_already_transparent_stays_transparent():
    source = Image.new("RGBA", (2, 1), (10, 20, 30, 255))
    source.putpixel((1, 0), (10, 20, 30, 0))
    mask = Image.new("L", (2, 1), 255)

    cutout = cutout_from_mask(source, mask)

    assert cutout.getpixel((0, 0))[3] == 255
    assert cutout.getpixel((1, 0))[3] == 0


def test_remove_to_cutout_asks_for_straight_alpha_and_keeps_source_transparency(tmp_path):
    path = tmp_path / "logo.png"
    source = Image.new("RGBA", (2, 1), (10, 20, 30, 255))
    source.putpixel((1, 0), (10, 20, 30, 0))
    source.save(path)
    calls = []

    def fake_remove(image, session, **kwargs):
        calls.append(kwargs)
        image.putalpha(Image.new("L", image.size, 200))
        return image

    cutout = remove_to_cutout(path, object(), fake_remove)

    assert calls == [{"putalpha": True}]
    assert cutout.getpixel((0, 0)) == (10, 20, 30, 200)
    assert cutout.getpixel((1, 0))[3] == 0
    assert ImageChops.difference(cutout.convert("RGB"), source.convert("RGB")).getbbox() is None
