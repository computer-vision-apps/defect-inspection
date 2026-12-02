"""Header checks that run before any image decoder touches an uploaded file."""
import struct

import cv2 as cv
import numpy as np
import pytest

from backend.inspection.store import Denied
from backend.inspection.uploads import MAX_PIXELS, PNG_SIGNATURE, ImageInfo, sniff


def encoded(extension: str, width: int, height: int) -> bytes:
    ok, data = cv.imencode(extension, np.full((height, width, 3), 128, np.uint8))
    assert ok
    return bytes(data)


@pytest.mark.parametrize("extension, kind", [(".png", "png"), (".jpg", "jpeg")])
def test_sniff_reads_the_size_from_the_header(extension: str, kind: str) -> None:
    assert sniff(encoded(extension, 96, 64)) == ImageInfo(kind, 96, 64)


@pytest.mark.parametrize("data", [
    b"",
    b"GIF89a" + bytes(40),
    b"\xff\xd8\xff",  # JPEG signature and nothing else
    b"\xff\xd8\xff\xe0",  # a segment marker without its length
    b"\xff\xd8\xff\xe0\x00",  # a length cut off after one byte
    b"\xff\xd8\xff\xe1\x00",
    b"\x89PNG\r\n\x1a\n" + bytes(4),  # PNG signature without a header chunk
])
def test_sniff_turns_every_malformed_header_into_a_415(data: bytes) -> None:
    with pytest.raises(Denied) as caught:
        sniff(data)
    assert (caught.value.status, caught.value.code) == (415, "unsupported_image")


def test_sniff_rejects_tiny_and_oversized_images_before_decoding() -> None:
    with pytest.raises(Denied) as small:
        sniff(encoded(".png", 16, 64))
    assert (small.value.status, small.value.code) == (422, "image_too_small")
    side = int(MAX_PIXELS**0.5) + 1
    header = PNG_SIGNATURE + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", side, side) + bytes(5)
    with pytest.raises(Denied) as large:  # no pixel data follows: the size check must not need any
        sniff(header)
    assert (large.value.status, large.value.code) == (413, "image_too_large")
