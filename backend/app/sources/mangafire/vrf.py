"""MangaFire signs every `/api/` request with a `vrf` parameter and encrypts the answers.

A port of `VrfSigner.kt` from the site's own Tachiyomi extension
(`src/all/mangafire` in yuzono/tachiyomi-extensions, re-read 2026-12-18) rather
than anything reverse engineered from traffic. The first scheme here - three
byte-substitution passes over the path - was retired by the site when it moved
from `/api` to `/api/v2`; a request signed that way now answers 404 "route could
not be found", which names the path and not the signature.

The scheme now has two halves:

- The request token is `<prefix>.<period>.<mac>`: a 10-minute period counter in
  base 36, and the first 16 characters of the URL-safe base64 of an HMAC-SHA256
  over `"<period>\\n<path>?<query>"`. The token expires with its period, which
  is why it is computed per request and never cached.
- A response with `x-enc: 1` is 12 bytes of IV followed by AES-GCM over a raw
  deflate stream of the JSON.

The prefix and both keys rotate with the site's daily rebuild and are read from
its own script (`keys.py`), so they are arguments here, never constants: the three
constants that used to sit in this file went stale within a day of being ported,
and every request then answered `key_retired`.

Its own module with its own tests so that the arithmetic stays checkable apart
from the key reading: if the MAC input drifts or the period is "tidied", a test
goes red here rather than every request quietly coming back unauthorised.
"""

import hashlib
import hmac
import time
import zlib
from base64 import urlsafe_b64encode
from urllib.parse import quote

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.sources.mangafire.keys import SiteKeys

IV_SIZE = 12
PERIOD_SECONDS = 600
_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def _base36(number: int) -> str:
    out = ""
    while number:
        number, rem = divmod(number, 36)
        out = _DIGITS[rem] + out
    return out or "0"


def target(path: str, params: list[tuple[str, str]]) -> str:
    """The path and query exactly as they will be sent, which is what is signed.

    The query is encoded here rather than left to httpx because the site
    recomputes the MAC from the bytes it receives: a bracket httpx leaves bare
    and the signature encoded as `%5B` would not match. Parameters keep the
    order given, for the same reason.
    """
    query = "&".join(f"{quote(name, safe='')}={quote(value, safe='')}" for name, value in params)
    return f"{path}?{query}" if query else path


def sign(request_target: str, keys: SiteKeys, *, now: float | None = None) -> str:
    """The `vrf` value for a request target (`target()`'s result)."""
    period = _base36(int((time.time() if now is None else now) // PERIOD_SECONDS))
    mac = hmac.new(keys.sign, f"{period}\n{request_target}".encode(), hashlib.sha256).digest()
    return f"{keys.prefix}.{period}.{urlsafe_b64encode(mac).decode()[:16]}"


def decrypt(body: bytes, keys: SiteKeys) -> bytes:
    """The JSON inside a response that arrived with `x-enc: 1`."""
    sealed = AESGCM(keys.data).decrypt(body[:IV_SIZE], body[IV_SIZE:], None)
    return zlib.decompress(sealed, -zlib.MAX_WBITS)
