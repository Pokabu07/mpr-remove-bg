from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.spatial import ConvexHull, QhullError

from .processor import clean_alpha_mask

DEFAULT_CUTOFF = 72
RETRY_CUTOFFS = (110, 40)
MIN_AGREEMENT = 0.8
MIN_COVERAGE = 0.01
MAX_COVERAGE = 0.9
EDGE_TOUCH_RATIO = 0.05
MIN_STRAY_RATIO = 0.0005
LEAK_HUE_TOLERANCE = 14
LEAK_MIN_SATURATION = 90
LEAK_PIXEL_SATURATION = 40
MIN_LEAK_RATIO = 0.002
MAX_LEAK_SHARE = 0.5
PRODUCT_SATURATION = 50
PRODUCT_MIN_VALUE = 60
MIN_RESTORE_RATIO = 0.005
BACKGROUND_COLOUR_SATURATION = 100
LEAK_ISSUE = "achtergrondkleur zat aan het product; die stukken zijn verwijderd, controleer de foto"
LEAK_UNSAFE_ISSUE = "achtergrondkleur lijkt ook het product te raken; niets verwijderd, controleer de foto"


@dataclass(frozen=True)
class QualityReport:
    issues: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.issues

    def summary(self) -> str:
        if self.ok:
            return "goed"
        return "let op: " + "; ".join(self.issues)


def foreground_mask(alpha: Image.Image | np.ndarray) -> np.ndarray:
    return np.asarray(alpha) >= 128


def _product_coloured(saturation: np.ndarray, value: np.ndarray) -> np.ndarray:
    return (saturation < PRODUCT_SATURATION) & (value >= PRODUCT_MIN_VALUE)


def _inside_product_hull(foreground: np.ndarray) -> np.ndarray:
    ys, xs = np.nonzero(foreground)
    try:
        hull = ConvexHull(np.column_stack([xs, ys]))
    except QhullError:
        return foreground
    polygon = [(int(xs[index]), int(ys[index])) for index in hull.vertices]
    mask = Image.new("L", (foreground.shape[1], foreground.shape[0]), 0)
    ImageDraw.Draw(mask).polygon(polygon, fill=255)
    return np.asarray(mask) > 0


def restore_product_pixels(cutout: Image.Image, source: Image.Image) -> Image.Image:
    alpha = np.asarray(cutout.getchannel("A"))
    foreground = foreground_mask(alpha)
    if not foreground.any() or foreground.all():
        return cutout

    hsv = np.asarray(source.convert("RGB").convert("HSV"))
    saturation, value = hsv[..., 1], hsv[..., 2]
    background = ~foreground
    coloured_background = background & (saturation >= BACKGROUND_COLOUR_SATURATION)
    if np.count_nonzero(coloured_background) < 0.5 * np.count_nonzero(background):
        return cutout

    candidates = (
        _inside_product_hull(foreground)
        & (alpha < 255)
        & _product_coloured(saturation, value)
    )
    labels, count = ndimage.label(candidates)
    if count == 0:
        return cutout
    sizes = np.asarray(ndimage.sum(candidates, labels, index=range(1, count + 1)))
    large = np.concatenate([[False], sizes >= MIN_RESTORE_RATIO * np.count_nonzero(foreground)])
    restore = large[labels]
    if not restore.any():
        return cutout

    restored_alpha = alpha.copy()
    restored_alpha[restore] = 255
    restored = cutout.copy()
    restored.putalpha(Image.fromarray(restored_alpha))
    return restored


def remove_background_leaks(
    cutout: Image.Image,
    source: Image.Image,
    pixel_saturation: int = LEAK_PIXEL_SATURATION,
) -> tuple[Image.Image, tuple[str, ...]]:
    alpha = np.asarray(cutout.getchannel("A"))
    foreground = foreground_mask(alpha)
    if not foreground.any() or foreground.all():
        return cutout, ()

    hsv = np.asarray(source.convert("RGB").convert("HSV")).astype(np.float64)
    hue, saturation, value = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    background = ~foreground
    colored_background = background & (saturation >= LEAK_MIN_SATURATION)
    if np.count_nonzero(colored_background) < 0.5 * np.count_nonzero(background):
        return cutout, ()

    angles = hue[colored_background] * (2 * np.pi / 256)
    background_hue = (np.arctan2(np.sin(angles).mean(), np.cos(angles).mean()) % (2 * np.pi)) * (256 / (2 * np.pi))
    hue_gap = np.abs(hue - background_hue)
    hue_gap = np.minimum(hue_gap, 256 - hue_gap)
    leak = foreground & (saturation >= pixel_saturation) & (hue_gap <= LEAK_HUE_TOLERANCE) & ~_product_coloured(saturation, value)

    labels, _ = ndimage.label(leak)
    touching_outside = leak & ndimage.binary_dilation(background)
    leak_labels = np.unique(labels[touching_outside])
    leak_labels = leak_labels[leak_labels > 0]
    removed = np.isin(labels, leak_labels)
    removed_count = np.count_nonzero(removed)
    if removed_count < MIN_LEAK_RATIO * foreground.size:
        return cutout, ()
    if removed_count > MAX_LEAK_SHARE * np.count_nonzero(foreground):
        return cutout, (LEAK_UNSAFE_ISSUE,)

    cleaned_alpha = alpha.copy()
    cleaned_alpha[removed] = 0
    cleaned = cutout.copy()
    cleaned.putalpha(Image.fromarray(cleaned_alpha))
    return cleaned, (LEAK_ISSUE,)


def check_mask(
    foreground: np.ndarray,
    reference: np.ndarray | None,
    min_agreement: float = MIN_AGREEMENT,
    min_stray_ratio: float = MIN_STRAY_RATIO,
) -> list[str]:
    coverage = float(foreground.mean())
    if coverage < MIN_COVERAGE:
        return ["geen product gevonden"]

    issues = []
    if coverage > MAX_COVERAGE:
        issues.append("achtergrond waarschijnlijk niet verwijderd")

    edges = (foreground[0], foreground[-1], foreground[:, 0], foreground[:, -1])
    if sum(float(edge.mean()) > EDGE_TOUCH_RATIO for edge in edges) >= 2:
        issues.append("product raakt meerdere randen; mogelijk afgesneden")

    labels, blob_count = ndimage.label(foreground)
    if blob_count > 1:
        sizes = np.asarray(ndimage.sum(foreground, labels, index=range(1, blob_count + 1)))
        strays = int(np.count_nonzero((sizes < sizes.max()) & (sizes >= min_stray_ratio * foreground.size)))
        if strays:
            issues.append(f"{strays} losse restjes buiten het product")

    if reference is not None:
        union = np.count_nonzero(foreground | reference)
        agreement = np.count_nonzero(foreground & reference) / union if union else 1.0
        if agreement < min_agreement:
            issues.append(f"de twee modellen zijn het oneens over de contour ({round(agreement * 100)}% overeenkomst)")
    return issues


def evaluate(
    cutout: Image.Image,
    cutoff: int,
    reference: np.ndarray | None,
    min_agreement: float = MIN_AGREEMENT,
    min_stray_ratio: float = MIN_STRAY_RATIO,
) -> QualityReport:
    foreground = foreground_mask(clean_alpha_mask(cutout.getchannel("A"), cutoff))
    return QualityReport(tuple(check_mask(foreground, reference, min_agreement, min_stray_ratio)))


@dataclass(frozen=True)
class Intervention:
    label: str
    base_cutoff: int
    retry_cutoffs: tuple[int, ...]
    min_agreement: float
    min_stray_ratio: float
    leak_saturation: int | None


INTERVENTIONS = (
    Intervention("Zacht", DEFAULT_CUTOFF, (), 0.7, 0.002, LEAK_PIXEL_SATURATION),
    Intervention("Normaal", DEFAULT_CUTOFF, (110,), MIN_AGREEMENT, MIN_STRAY_RATIO, LEAK_PIXEL_SATURATION),
    Intervention("Sterk", 110, (150,), 0.9, 0.0002, 30),
)
DEFAULT_INTERVENTION_INDEX = 1


def choose_best_cutoff(
    cutout: Image.Image,
    base_cutoff: int,
    reference: np.ndarray | None,
    retry_cutoffs: tuple[int, ...] = RETRY_CUTOFFS,
    min_agreement: float = MIN_AGREEMENT,
    min_stray_ratio: float = MIN_STRAY_RATIO,
) -> tuple[int, QualityReport]:
    candidates = [base_cutoff] + [cutoff for cutoff in retry_cutoffs if cutoff != base_cutoff]
    best_cutoff = base_cutoff
    best_report = None
    for cutoff in candidates:
        report = evaluate(cutout, cutoff, reference, min_agreement, min_stray_ratio)
        if best_report is None or len(report.issues) < len(best_report.issues):
            best_cutoff, best_report = cutoff, report
        if report.ok:
            break
    return best_cutoff, best_report
