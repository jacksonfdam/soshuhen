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


# What the site's script did when it stopped working: it asked the document for a
# devtool-blocker, needed setInterval, and kept its holder private unless its own
# top-level `this` was the global object, which is only so outside a module.
SCRIPT_THAT_NEEDS_A_BROWSER = """
if (document.querySelector('[disable-devtool-auto]') !== null) throw new Error('blocked');
document.addEventListener('x', () => {});
setInterval(() => {}, 1000);
const sink = this === globalThis ? globalThis : Object.create(null);
const holder = Object.create(null);
holder.entry = {
  kid: 'dom',
  material() { return new Uint8Array(1088).fill(7); },
};
sink.__comixStub = holder;
export { holder as h };
"""


def test_script_that_probes_the_document_and_hides_its_key_unless_global():
    kid, material = read_key(SCRIPT_THAT_NEEDS_A_BROWSER, base_url=BASE)
    assert kid == "dom"
    assert material == bytes([7]) * 1088
