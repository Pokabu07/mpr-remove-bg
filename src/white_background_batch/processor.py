from PIL import Image


WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
DEFAULT_SHADOW_CUTOFF = 16


def clean_alpha_mask(mask: Image.Image, shadow_cutoff: int = DEFAULT_SHADOW_CUTOFF) -> Image.Image:
    """Suppress faint segmentation pixels while keeping a soft foreground edge."""
    if not 0 <= shadow_cutoff < 255:
        raise ValueError("shadow_cutoff must be between 0 and 254")

    grayscale = mask.convert("L")
    scale = 255 / (255 - shadow_cutoff)
    lookup = [0 if alpha <= shadow_cutoff else round((alpha - shadow_cutoff) * scale) for alpha in range(256)]
    return grayscale.point(lookup)


def crop_to_foreground(
    cutout: Image.Image,
    shadow_cutoff: int = DEFAULT_SHADOW_CUTOFF,
    padding_percent: float = 0.01,
) -> Image.Image:
    """Trim transparent margins around the mask, retaining a small safety border."""
    foreground = cutout.convert("RGBA")
    bounds = clean_alpha_mask(foreground.getchannel("A"), shadow_cutoff).getbbox()
    if bounds is None:
        return foreground

    padding = max(2, round(max(foreground.size) * padding_percent))
    left, top, right, bottom = bounds
    return foreground.crop(
        (
            max(0, left - padding),
            max(0, top - padding),
            min(foreground.width, right + padding),
            min(foreground.height, bottom + padding),
        )
    )


def composite_on_background(
    cutout: Image.Image,
    background_color: tuple[int, int, int] | None = WHITE,
    shadow_cutoff: int = DEFAULT_SHADOW_CUTOFF,
) -> Image.Image:
    """Composite onto a solid color or retain alpha for a transparent background."""
    foreground = cutout.convert("RGBA")
    alpha = clean_alpha_mask(foreground.getchannel("A"), shadow_cutoff)
    if background_color is None:
        foreground.putalpha(alpha)
        return foreground

    if len(background_color) != 3 or any(not 0 <= channel <= 255 for channel in background_color):
        raise ValueError("background_color must contain three RGB values from 0 to 255")

    output = Image.new("RGB", foreground.size, background_color)
    output.paste(foreground.convert("RGB"), mask=alpha)
    return output


def composite_on_white(cutout: Image.Image, shadow_cutoff: int = DEFAULT_SHADOW_CUTOFF) -> Image.Image:
    return composite_on_background(cutout, WHITE, shadow_cutoff)