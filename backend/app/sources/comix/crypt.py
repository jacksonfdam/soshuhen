"""Comix answers marked `x-enc: 3` are XOR-masked, then raw-deflated JSON.

A port of `SiteKey.decrypt` in the site's Tachiyomi extension. The first two
bytes are a big-endian start; modulo the mask size it is where in the 1024-byte
mask the stream begins, and the index wraps for anything longer.
"""

import zlib

from app.sources.comix.sign import MASK_SIZE, SiteKey


def decrypt(key: SiteKey, data: bytes) -> bytes:
    if len(data) < 2:
        raise ValueError("encrypted response is too short")
    rotation = int.from_bytes(data[:2], "big") % MASK_SIZE
    mask = key.mask
    deflated = bytes(b ^ mask[(rotation + i) % MASK_SIZE] for i, b in enumerate(data[2:]))
    return zlib.decompress(deflated, -zlib.MAX_WBITS)
