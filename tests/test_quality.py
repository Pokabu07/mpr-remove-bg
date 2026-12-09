import numpy as np
from PIL import Image

from white_background_batch.quality import (
    LEAK_ISSUE,
    check_mask,
    choose_best_cutoff,
    evaluate,
    foreground_mask,
    remove_background_leaks,
)


def _cutout(alpha: np.ndarray) -> Image.Image:
    cutout = Image.new("RGBA", (alpha.shape[1], alpha.shape[0]), (20, 80, 140, 255))
    cutout.putalpha(Image.fromarray((alpha * 255).astype(np.uint8)))
    return cutout


def _product(size: int = 200) -> np.ndarray:
    alpha = np.zeros((size, size), dtype=bool)
    alpha[60:140, 60:140] = True
    return alpha


def test_clean_product_passes_all_checks():
    assert check_mask(_product(), None) == []


def test_empty_mask_reports_missing_product():
    assert check_mask(np.zeros((200, 200), dtype=bool), None) == ["geen product gevonden"]


def test_full_frame_mask_reports_background_not_removed():
    assert "achtergrond waarschijnlijk niet verwijderd" in check_mask(np.ones((200, 200), dtype=bool), None)


def test_product_touching_two_edges_is_flagged_as_possibly_cropped():
    alpha = np.zeros((200, 200), dtype=bool)
    alpha[80:120, :] = True

    assert "product raakt meerdere randen; mogelijk afgesneden" in check_mask(alpha, None)


def test_loose_blob_away_from_product_is_counted_as_stray():
    alpha = _product()
    alpha[5:11, 5:11] = True

    assert check_mask(alpha, None) == ["1 losse restjes buiten het product"]


def test_disagreeing_reference_mask_is_flagged():
    product = _product()
    reference = np.zeros_like(product)
    reference[60:140, 110:200] = True

    issues = check_mask(product, reference)

    assert len(issues) == 1
    assert issues[0].startswith("de twee modellen zijn het oneens")


def test_matching_reference_mask_passes():
    product = _product()

    assert check_mask(product, product.copy()) == []


def test_foreground_mask_uses_half_alpha_threshold():
    alpha = np.array([[127, 128]], dtype=np.uint8)

    assert foreground_mask(alpha).tolist() == [[False, True]]


def test_choose_best_cutoff_keeps_base_when_clean():
    cutout = _cutout(_product())

    cutoff, report = choose_best_cutoff(cutout, 72, _product())

    assert cutoff == 72
    assert report.ok
    assert report.summary() == "goed"


def test_choose_best_cutoff_retries_with_higher_cutoff_to_remove_faint_stray():
    alpha = _product().astype(np.uint8) * 255
    alpha[5:11, 5:11] = 170
    cutout = Image.new("RGBA", (200, 200), (20, 80, 140, 255))
    cutout.putalpha(Image.fromarray(alpha))

    cutoff, report = choose_best_cutoff(cutout, 72, _product())

    assert cutoff == 110
    assert report.ok
    assert evaluate(cutout, 72, _product()).issues == ("1 losse restjes buiten het product",)


def test_choose_best_cutoff_without_retries_keeps_base_even_when_flagged():
    alpha = _product().astype(np.uint8) * 255
    alpha[5:11, 5:11] = 170
    cutout = Image.new("RGBA", (200, 200), (20, 80, 140, 255))
    cutout.putalpha(Image.fromarray(alpha))

    cutoff, report = choose_best_cutoff(cutout, 40, _product(), retry_cutoffs=())

    assert cutoff == 40
    assert report.issues == ("1 losse restjes buiten het product",)


def test_summary_lists_reasons_for_flagged_photo():
    report = evaluate(_cutout(_product()), 72, np.zeros((200, 200), dtype=bool))

    assert report.summary().startswith("let op: ")


def _red_scene(alpha: np.ndarray) -> tuple[Image.Image, Image.Image]:
    source = Image.new("RGB", (100, 100), (200, 20, 30))
    source.paste((150, 150, 150), (30, 40, 70, 80))
    cutout = Image.new("RGBA", (100, 100), (150, 150, 150, 255))
    cutout.putalpha(Image.fromarray(alpha))
    return cutout, source


def test_red_backdrop_kept_as_foreground_is_removed():
    alpha = np.zeros((100, 100), dtype=np.uint8)
    alpha[40:80, 30:70] = 255
    alpha[20:40, 30:70] = 255
    cutout, source = _red_scene(alpha)

    cleaned, issues = remove_background_leaks(cutout, source)

    cleaned_alpha = np.asarray(cleaned.getchannel("A"))
    assert cleaned_alpha[25, 50] == 0
    assert cleaned_alpha[60, 50] == 255
    assert issues == (LEAK_ISSUE,)


def test_red_detail_enclosed_by_product_is_kept():
    alpha = np.zeros((100, 100), dtype=np.uint8)
    alpha[40:80, 30:70] = 255
    cutout, source = _red_scene(alpha)
    source.paste((200, 20, 30), (45, 50, 55, 55))

    cleaned, issues = remove_background_leaks(cutout, source)

    assert np.array_equal(np.asarray(cleaned.getchannel("A")), alpha)
    assert issues == ()


def test_stricter_agreement_flags_overlap_that_lenient_level_accepts():
    product = _product()
    reference = product.copy()
    reference[60:140, 130:140] = False

    assert check_mask(product, reference, min_agreement=0.7) == []
    assert len(check_mask(product, reference, min_agreement=0.9)) == 1


def test_white_backdrop_is_left_untouched():
    alpha = np.zeros((100, 100), dtype=np.uint8)
    alpha[40:80, 30:70] = 255
    alpha[20:40, 30:70] = 255
    cutout, _ = _red_scene(alpha)
    source = Image.new("RGB", (100, 100), (255, 255, 255))
    source.paste((150, 150, 150), (30, 40, 70, 80))

    cleaned, issues = remove_background_leaks(cutout, source)

    assert np.array_equal(np.asarray(cleaned.getchannel("A")), alpha)
    assert issues == ()
