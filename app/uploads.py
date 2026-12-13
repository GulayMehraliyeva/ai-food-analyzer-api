"""Image upload validation and storage (FR-10: JPEG or PNG, up to 5 MB). Pure Python."""

import uuid
from dataclasses import dataclass
from pathlib import Path

from app.exceptions import UploadError
from app.limits import DEFAULT_MAX_UPLOAD_BYTES

_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class ImageInfo:
    ext: str    # "jpg" or "png"
    mime: str   # "image/jpeg" or "image/png"


def detect_image_type(data: bytes) -> ImageInfo | None:
    """Look at the file's first bytes, not at the file name or the declared type."""
    if data.startswith(_JPEG_MAGIC):
        return ImageInfo("jpg", "image/jpeg")
    if data.startswith(_PNG_MAGIC):
        return ImageInfo("png", "image/png")
    return None


def validate_image(data: bytes, max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES) -> ImageInfo:
    """Return the image type or raise UploadError with a message that is safe to show in the UI."""
    if not data:
        raise UploadError("empty", "The uploaded file is empty. Choose a JPEG or PNG photo of your meal.")
    if len(data) > max_bytes:
        raise UploadError("too_large", f"The image is larger than {max_bytes // (1024 * 1024)} MB. Choose a smaller photo.")
    info = detect_image_type(data)
    if info is None:
        raise UploadError("unsupported", "Only JPEG and PNG images are accepted. Choose a .jpg, .jpeg or .png photo.")
    return info


def save_image(upload_dir: str, user_id: str, data: bytes, info: ImageInfo) -> str:
    """Write the image to <upload_dir>/<user_id>/<random>.<ext> and return the stored path.

    The returned value (`uploads/<user>/<file>`) is what is saved as `imagePath`.
    """
    folder = Path(upload_dir) / user_id
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{info.ext}"
    (folder / name).write_bytes(data)
    return f"uploads/{user_id}/{name}"


def resolve_image_path(upload_dir: str, image_path: str) -> Path | None:
    """Map a stored `imagePath` back to a file inside upload_dir (None if missing or outside it)."""
    prefix = "uploads/"
    if not image_path.startswith(prefix):
        return None
    root = Path(upload_dir).resolve()
    candidate = (root / image_path[len(prefix):]).resolve()
    if root not in candidate.parents or not candidate.is_file():
        return None
    return candidate


def optimize_image(data: bytes) -> tuple[bytes, str]:
    """Decode and re-encode a bounded image for the vision API; strip metadata."""
    from io import BytesIO
    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        with Image.open(BytesIO(data)) as image:
            if image.width * image.height > 25_000_000:
                raise UploadError("too_large", "The decoded image is too large.")
            image = ImageOps.exif_transpose(image)
            image.thumbnail((1024, 1024))
            if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                rgba = image.convert("RGBA")
                canvas = Image.new("RGB", rgba.size, "white")
                canvas.paste(rgba, mask=rgba.getchannel("A"))
                image = canvas
            else:
                image = image.convert("RGB")
            output = BytesIO()
            image.save(output, format="JPEG", quality=85)
            return output.getvalue(), "image/jpeg"
    except (OSError, ValueError, Image.DecompressionBombError, UnidentifiedImageError):
        raise UploadError("unsupported", "The photo is corrupt or cannot be decoded.") from None
