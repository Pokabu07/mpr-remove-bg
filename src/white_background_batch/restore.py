from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from .processing import compose_preview
from .processor import DEFAULT_SHADOW_CUTOFF, WHITE

EDIT_MAX_SIDE = 1200
FEATHER_RADIUS = 1.5
UNDO_STEPS = 25


def load_source_rgba(path: Path, auto_orient: bool = False) -> Image.Image:
    with Image.open(path) as opened_image:
        source = ImageOps.exif_transpose(opened_image) if auto_orient else opened_image
        return source.convert("RGBA")


def restore_pixels(cutout: Image.Image, source: Image.Image, mask: Image.Image) -> Image.Image:
    """Fill masked areas (255 = fully restored) with the original photo pixels."""
    cutout_rgb = cutout.convert("RGB")
    source_rgb = source.convert("RGB")
    alpha = cutout.getchannel("A")
    solid = Image.new("L", cutout.size, 255)
    rgb = Image.composite(source_rgb, cutout_rgb, mask)
    new_alpha = Image.composite(solid, alpha, mask)
    return Image.merge("RGBA", (*rgb.split(), new_alpha))


def apply_edits(
    cutout: Image.Image, source: Image.Image, restore: Image.Image, erase: Image.Image
) -> Image.Image:
    """Restore masked pixels from the source, then make erased areas transparent."""
    result = restore_pixels(cutout, source, restore)
    alpha = ImageChops.multiply(result.getchannel("A"), ImageOps.invert(erase))
    result.putalpha(alpha)
    return result


def _stamp(draw: ImageDraw.ImageDraw, start: tuple[float, float], point: tuple[float, float], brush: float, fill: int) -> None:
    if start != point:
        draw.line([start, point], fill=fill, width=int(brush * 2))
    for cx, cy in (start, point):
        draw.ellipse([cx - brush, cy - brush, cx + brush, cy + brush], fill=fill)


class RestoreEditor:
    """Keeps a cutout and a restore brush mask at a bounded editing resolution."""

    def __init__(
        self,
        cutout: Image.Image,
        source: Image.Image,
        background_color: tuple[int, int, int] | None = WHITE,
        auto_crop: bool = False,
        shadow_cutoff: int = DEFAULT_SHADOW_CUTOFF,
    ) -> None:
        self.cutout_full = cutout.convert("RGBA")
        self.source_full = source.convert("RGBA")
        self.background_color = background_color
        self.auto_crop = auto_crop
        self.shadow_cutoff = shadow_cutoff

        scale = min(1.0, EDIT_MAX_SIDE / max(cutout.size))
        self.edit_size = (max(1, round(cutout.width * scale)), max(1, round(cutout.height * scale)))
        if scale < 1.0:
            self.cutout = self.cutout_full.resize(self.edit_size, Image.Resampling.LANCZOS)
            self.source = self.source_full.resize(self.edit_size, Image.Resampling.LANCZOS)
        else:
            self.cutout = self.cutout_full
            self.source = self.source_full

        self.mask = Image.new("L", self.edit_size, 0)
        self.erase_mask = Image.new("L", self.edit_size, 0)
        self._draw = ImageDraw.Draw(self.mask)
        self._erase_draw = ImageDraw.Draw(self.erase_mask)
        self._last_point: tuple[float, float] | None = None
        self.has_edits = False
        self._history: list[tuple[Image.Image, Image.Image, bool]] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._history)

    def _remember(self) -> None:
        self._history.append((self.mask.copy(), self.erase_mask.copy(), self.has_edits))
        del self._history[:-UNDO_STEPS]

    def undo(self) -> bool:
        """Take back the latest stroke (or the latest reset). Returns False when there is nothing to undo."""
        if not self._history:
            return False
        mask, erase_mask, had_edits = self._history.pop()
        self.mask.paste(mask)
        self.erase_mask.paste(erase_mask)
        self.has_edits = had_edits
        self._last_point = None
        return True

    def stroke_to(self, x: float, y: float, radius: float, first: bool, erase: bool = False) -> None:
        """Paint a round brush stroke; x, y and radius are fractions of the image width/height.

        A restore stroke clears any erasing under it and an erase stroke clears any restoring,
        so the most recent stroke always wins.
        """
        if first or self._last_point is None:
            self._remember()
        width, height = self.edit_size
        point = (x * width, y * height)
        brush = max(1.0, radius * width)
        start = point if first or self._last_point is None else self._last_point
        if erase:
            _stamp(self._erase_draw, start, point, brush, 255)
            _stamp(self._draw, start, point, brush, 0)
        else:
            _stamp(self._draw, start, point, brush, 255)
            _stamp(self._erase_draw, start, point, brush, 0)
        self._last_point = point
        self.has_edits = True

    def end_stroke(self) -> None:
        self._last_point = None

    def reset(self) -> None:
        if self.has_edits:
            self._remember()
        self._draw.rectangle([0, 0, self.edit_size[0], self.edit_size[1]], fill=0)
        self._erase_draw.rectangle([0, 0, self.edit_size[0], self.edit_size[1]], fill=0)
        self._last_point = None
        self.has_edits = False

    def preview_image(self) -> Image.Image:
        cutout = self.cutout
        if self.has_edits:
            restore = self.mask.filter(ImageFilter.GaussianBlur(FEATHER_RADIUS))
            erase = self.erase_mask.filter(ImageFilter.GaussianBlur(FEATHER_RADIUS))
            cutout = apply_edits(self.cutout, self.source, restore, erase)
        return compose_preview(cutout, self.background_color, self.auto_crop, self.shadow_cutoff)

    def full_resolution_cutout(self) -> Image.Image:
        if not self.has_edits:
            return self.cutout_full
        restore = self.mask.resize(self.cutout_full.size, Image.Resampling.BILINEAR)
        erase = self.erase_mask.resize(self.cutout_full.size, Image.Resampling.BILINEAR)
        return apply_edits(self.cutout_full, self.source_full, restore, erase)
