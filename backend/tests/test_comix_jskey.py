"""The site builds its signing key inside an obfuscated script. These tests use a
stub with the same shape, so they run without the site; the real script is
covered by an opt-in test that reads a saved copy.
"""

import os
import time
from pathlib import Path

import pytest

from app.sources.comix.jskey import KeyReadError, read_key

STUB = (Path(__file__).parent / "fixtures" / "comix_secure_stub.js").read_text()
BASE = "https://comix.li"


def test_reads_kid_and_material_from_null_prototype_holder():
    kid, material = read_key(STUB, base_url=BASE)
    assert kid == "tst"
    assert len(material) == 1088
    assert material[1087] == 1087 % 256


def test_late_script_error_does_not_lose_the_key():
    # The stub throws after defining the holder; the key is still returned.
    assert read_key(STUB, base_url=BASE)[0] == "tst"


def test_no_holder_raises_key_read_error():
    with pytest.raises(KeyReadError, match="holder"):
        read_key("globalThis.x = 1;", base_url=BASE)


def test_wrong_material_length_raises():
    short = STUB.replace("1088", "10")
    with pytest.raises(KeyReadError):
        read_key(short, base_url=BASE)


def test_runaway_script_hits_time_limit():
    started = time.monotonic()
    with pytest.raises(KeyReadError, match="time"):
        read_key("while (true) {}", base_url=BASE, time_limit=0.5)
    assert time.monotonic() - started < 5


def test_each_read_uses_a_fresh_context():
    read_key(STUB, base_url=BASE)
    with pytest.raises(KeyReadError):
        read_key("globalThis.y = 2;", base_url=BASE)


@pytest.mark.skipif(not os.environ.get("COMIX_SECURE_JS"), reason="needs a saved secure-*.js")
def test_real_script_yields_key():
    script = Path(os.environ["COMIX_SECURE_JS"]).read_text()
    kid, material = read_key(script, base_url=BASE)
    assert kid
    assert len(material) == 1088
