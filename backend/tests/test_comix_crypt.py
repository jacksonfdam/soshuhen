"""Response decryption: XOR against a rotating 1024-byte mask, then raw deflate."""

import hashlib
import zlib

import pytest

from app.sources.comix.crypt import decrypt
from app.sources.comix.sign import SiteKey

MASK = bytes((i * 7 + 3) % 256 for i in range(1024))
KEY = SiteKey.of("tst", bytes(64) + MASK)


def _encrypt(plain: bytes, start: int) -> bytes:
    compressor = zlib.compressobj(wbits=-15)
    deflated = compressor.compress(plain) + compressor.flush()
    rotation = start % 1024
    body = bytes(b ^ MASK[(rotation + i) % 1024] for i, b in enumerate(deflated))
    return start.to_bytes(2, "big") + body


@pytest.mark.parametrize("start", [0, 1023, 65535])
def test_round_trip_with_rotation_and_wrap(start):
    # Incompressible enough to stay well past 1024 bytes after deflate, so the
    # mask index has to wrap rather than just start late.
    plain = b"".join(hashlib.sha256(i.to_bytes(4, "big")).digest() for i in range(100))
    assert decrypt(KEY, _encrypt(plain, start)) == plain


def test_too_short_raises():
    with pytest.raises(ValueError):
        decrypt(KEY, b"\x00")
