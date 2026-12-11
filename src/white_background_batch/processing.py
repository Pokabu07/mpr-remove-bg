from pathlib import Path
from typing import Callable

from PIL import Image, ImageChops, ImageOps

from .processor import BLACK, DEFAULT_SHADOW_CUTOFF, WHITE, composite_on_background, crop_to_foreground


def prepare_output_directory(output_dir: Path | str) -> Path:
    directory_text = str(output_dir).strip()
    if not directory_text:
        raise ValueError("Kies eerst een uitvoermap.")
    directory = Path(directory_text).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if not directory.is_dir():
        raise NotADirectoryError(f"De uitvoermap is geen map: {directory}")
    return directory


def unique_output_path(
    source: Path,
    output_dir: Path,
    image_format: str,
    background_name: str = "white",
) -> Path:
    extension = ".png" if image_format == "PNG" else ".jpg"
    base = output_dir / f"{source.stem}_{background_name}{extension}"
    candidate = base
    suffix = 2
    while candidate.exists():
        candidate = output_dir / f"{source.stem}_{background_name}_{suffix}{extension}"
        suffix += 1
    return candidate


def cutout_from_mask(source: Image.Image, mask: Image.Image) -> Image.Image:
    """Make the mask the alpha channel and leave the colours untouched ("straight" alpha).

    Compositing then gives the exact blend of photo and background at soft edges; scaling the colours by the
    mask first (as rembg's default cutout does) would make edge pixels too dark. A source that already
    has transparency keeps it.
    """
    cutout = source.convert("RGBA")
    alpha = mask.convert("L")
    source_alpha = cutout.getchannel("A")
    if source_alpha.getextrema()[0] < 255:
        alpha = ImageChops.multiply(alpha, source_alpha)
    cutout.putalpha(alpha)
    return cutout


def remove_to_cutout(
    source_path: Path,
    session: object,
    remove_background: Callable[..., Image.Image] | None = None,
    auto_orient: bool = False,
) -> Image.Image:
    if remove_background is None:
        from rembg import remove

        remove_background = remove

    with Image.open(source_path) as opened_image:
        oriented = ImageOps.exif_transpose(opened_image) if auto_orient else opened_image
        source = oriented.convert("RGBA")
    source_alpha = source.getchannel("A")
    cutout = remove_background(source, session=session, putalpha=True).convert("RGBA")
    if source_alpha.getextrema()[0] < 255:
        cutout.putalpha(ImageChops.multiply(cutout.getchannel("A"), source_alpha))
    return cutout


def compose_preview(
    cutout: Image.Image,
    background_color: tuple[int, int, int] | None = WHITE,
    auto_crop: bool = False,
    shadow_cutoff: int = DEFAULT_SHADOW_CUTOFF,
) -> Image.Image:
    if auto_crop:
        cutout = crop_to_foreground(cutout, shadow_cutoff)
    return composite_on_background(cutout, background_color, shadow_cutoff)


def make_preview(
    source_path: Path,
    session: object,
    remove_background: Callable[..., Image.Image] | None = None,
    shadow_cutoff: int = DEFAULT_SHADOW_CUTOFF,
    background_color: tuple[int, int, int] | None = WHITE,
    auto_crop: bool = False,
    auto_orient: bool = False,
) -> Image.Image:
    cutout = remove_to_cutout(source_path, session, remove_background, auto_orient)
    return compose_preview(cutout, background_color, auto_crop, shadow_cutoff)


def validate_export(image_format: str, background_color: tuple[int, int, int] | None) -> None:
    if image_format not in {"PNG", "JPEG"}:
        raise ValueError("image_format must be PNG or JPEG")
    if background_color is None and image_format == "JPEG":
        raise ValueError("JPG ondersteunt geen transparante achtergrond; kies PNG")


def save_cutout(
    cutout: Image.Image,
    source_path: Path,
    output_dir: Path,
    image_format: str,
    background_color: tuple[int, int, int] | None = WHITE,
    auto_crop: bool = False,
    shadow_cutoff: int = DEFAULT_SHADOW_CUTOFF,
    jpeg_quality: int = 92,
) -> Path:
    validate_export(image_format, background_color)
    output_dir = prepare_output_directory(output_dir)
    result = compose_preview(cutout, background_color, auto_crop, shadow_cutoff)

    if background_color == BLACK:
        background_name = "black"
    elif background_color == WHITE:
        background_name = "white"
    else:
        background_name = "transparent"
    if image_format == "JPEG":
        save_options = {"quality": jpeg_quality, "optimize": True, "subsampling": 0}
    else:
        save_options = {"compress_level": 1}

    extension = ".png" if image_format == "PNG" else ".jpg"
    base = output_dir / f"{source_path.stem}_{background_name}{extension}"
    suffix = 1
    while True:
        output_path = base if suffix == 1 else base.with_name(f"{base.stem}_{suffix}{base.suffix}")
        try:
            output_file = output_path.open("xb")
        except FileExistsError:
            suffix += 1
            continue
        try:
            with output_file:
                result.save(output_file, format=image_format, **save_options)
        except Exception as error:
            try:
                output_path.unlink(missing_ok=True)
            except OSError as cleanup_error:
                raise OSError(
                    f"Opslaan is mislukt en het onvolledige bestand kon niet worden verwijderd: "
                    f"{output_path} ({cleanup_error})"
                ) from error
            raise
        return output_path


def process_file(
    source_path: Path,
    output_dir: Path,
    session: object,
    image_format: str,
    remove_background: Callable[..., Image.Image] | None = None,
    shadow_cutoff: int = DEFAULT_SHADOW_CUTOFF,
    background_color: tuple[int, int, int] | None = WHITE,
    auto_crop: bool = False,
    jpeg_quality: int = 92,
    auto_orient: bool = False,
) -> Path:
    validate_export(image_format, background_color)

    if remove_background is None:
        from rembg import remove

        remove_background = remove

    cutout = remove_to_cutout(source_path, session, remove_background, auto_orient)
    return save_cutout(
        cutout,
        source_path,
        output_dir,
        image_format,
        background_color=background_color,
        auto_crop=auto_crop,
        shadow_cutoff=shadow_cutoff,
        jpeg_quality=jpeg_quality,
    )