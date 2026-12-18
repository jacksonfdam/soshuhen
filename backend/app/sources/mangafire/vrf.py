"""MangaFire signs every `/api/` request with a `vrf` parameter and encrypts the answers.

A port of `VrfSigner.kt` from the site's own Tachiyomi extension
(`src/all/mangafire` in yuzono/tachiyomi-extensions, re-read 2026-12-18) rather
than anything reverse engineered from traffic. The first scheme here - three
byte-substitution passes over the path - was retired by the site when it moved
from `/api` to `/api/v2`; a request signed that way now answers 404 "route could
not be found", which names the path and not the signature.

The scheme now has two halves:

- The request token is `utl.<period>.<mac>`: a 10-minute period counter in
  base 36, and the first 16 characters of the URL-safe base64 of an HMAC-SHA256
  over `"<period>\\n<path>?<query>"`. The token expires with its period, which
  is why it is computed per request and never cached.
- A response with `x-enc: 1` is 12 bytes of IV followed by AES-GCM over a raw
  deflate stream of the JSON.

Its own module with its own tests for one reason. The site has every incentive
to rotate these keys, and when it does every request fails at once with nothing
in the failure naming the cause. A signer that is separate and covered is one
whose tests go red the moment the constants stop matching the extension they
came from.
"""

import hashlib
import hmac
import time
import zlib
from base64 import urlsafe_b64encode
from urllib.parse import quote

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SIGN_KEY = bytes.fromhex("094a0f89c9824dc1c39867de5ad376c0173f4f48554d3bed808732de70132e96")
DATA_KEY = bytes.fromhex("b60ceae8b003f9d2e44e28cd96bc90b041c675b05a2062bbad46032ee2783ec7")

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


def sign(request_target: str, *, now: float | None = None) -> str:
    """The `vrf` value for a request target (`target()`'s result)."""
    period = _base36(int((time.time() if now is None else now) // PERIOD_SECONDS))
    mac = hmac.new(SIGN_KEY, f"{period}\n{request_target}".encode(), hashlib.sha256).digest()
    return f"utl.{period}.{urlsafe_b64encode(mac).decode()[:16]}"


def decrypt(body: bytes) -> bytes:
    """The JSON inside a response that arrived with `x-enc: 1`."""
    sealed = AESGCM(DATA_KEY).decrypt(body[:IV_SIZE], body[IV_SIZE:], None)
    return zlib.decompress(sealed, -zlib.MAX_WBITS)
