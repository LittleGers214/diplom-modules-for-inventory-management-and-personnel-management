from io import BytesIO

import pytest
from PIL import Image

from app.core.exceptions import DomainError
from app.services.inventories import InventoryService


def photo_service(max_bytes: int = 2 * 1024 * 1024) -> InventoryService:
    service = object.__new__(InventoryService)
    service.photo_max_bytes = max_bytes
    return service


def jpeg(width: int = 1800, height: int = 900) -> bytes:
    output = BytesIO()
    image = Image.new("RGB", (width, height), "red")
    exif = Image.Exif()
    exif[315] = "test author"
    image.save(output, format="JPEG", exif=exif)
    return output.getvalue()


def test_photo_is_resized_and_metadata_is_removed() -> None:
    content, mime = photo_service().normalize_photo(jpeg(), "image/jpeg")

    with Image.open(BytesIO(content)) as image:
        assert mime == "image/jpeg"
        assert max(image.size) == 1600
        assert not image.getexif()


def test_photo_content_must_match_declared_mime() -> None:
    with pytest.raises(DomainError) as error:
        photo_service().normalize_photo(jpeg(), "image/webp")

    assert error.value.code == "invalid_photo_mime"


def test_invalid_or_oversized_photo_is_rejected() -> None:
    with pytest.raises(DomainError) as invalid:
        photo_service().normalize_photo(b"<svg/>", "image/jpeg")
    assert invalid.value.code == "invalid_photo"

    with pytest.raises(DomainError) as oversized:
        photo_service(max_bytes=5).normalize_photo(jpeg(), "image/jpeg")
    assert oversized.value.code == "photo_too_large"
