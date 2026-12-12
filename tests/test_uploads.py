import pytest

from app.exceptions import UploadError
from app.uploads import detect_image_type, resolve_image_path, save_image, validate_image

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 50
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 50


def test_detects_jpeg_and_png_by_signature():
    assert detect_image_type(JPEG).ext == "jpg"
    assert detect_image_type(PNG).mime == "image/png"
    assert detect_image_type(b"GIF89a....") is None
    assert detect_image_type(b"<html>") is None


def test_validate_image_rejects_empty_large_and_other_types():
    with pytest.raises(UploadError) as e:
        validate_image(b"")
    assert e.value.kind == "empty"
    with pytest.raises(UploadError) as e:
        validate_image(JPEG + b"0" * 100, max_bytes=100)
    assert e.value.kind == "too_large" and "MB" in e.value.message
    with pytest.raises(UploadError) as e:
        validate_image(b"GIF89a" + b"0" * 20)
    assert e.value.kind == "unsupported" and "JPEG and PNG" in e.value.message


def test_exactly_five_megabytes_is_accepted():
    limit = 5 * 1024 * 1024
    assert validate_image(JPEG + b"0" * (limit - len(JPEG)), limit).ext == "jpg"
    with pytest.raises(UploadError):
        validate_image(JPEG + b"0" * (limit - len(JPEG) + 1), limit)


def test_save_and_resolve_image(tmp_path):
    info = validate_image(PNG)
    stored = save_image(str(tmp_path), "user-a", PNG, info)
    assert stored.startswith("uploads/user-a/") and stored.endswith(".png")
    path = resolve_image_path(str(tmp_path), stored)
    assert path is not None and path.read_bytes() == PNG


def test_resolve_image_path_blocks_traversal_and_missing_files(tmp_path):
    (tmp_path / "secret.txt").write_text("x")
    assert resolve_image_path(str(tmp_path / "up"), "uploads/../secret.txt") is None
    assert resolve_image_path(str(tmp_path), "uploads/user-a/missing.jpg") is None
    assert resolve_image_path(str(tmp_path), "other/user-a/x.jpg") is None
