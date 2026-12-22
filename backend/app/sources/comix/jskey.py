"""Read the signing key Comix builds in `secure-*.js`.

The 1088 bytes are not a literal anywhere in the site: an obfuscated module
computes them at load and leaves `{kid, material()}` on a null-prototype global,
which the extension reads out of a WebView. This does the same in QuickJS, which
has no DOM, so the script gets only the few globals it touches while loading.

The script is third-party code. It runs in a context of its own per call, under a
time and memory limit, with nothing bound to the host, so a script that loops, or
that tries to keep state between reads, cannot reach anything here.
"""

import json
import re
from urllib.parse import urlsplit

import quickjs

from app.sources.comix.sign import MATERIAL_SIZE


class KeyReadError(RuntimeError):
    pass


# The script is an ES module only because of its closing `export {...}`. Run as a
# module its top-level `this` is undefined, and the script's own check
# `this === globalThis` then keeps everything it defines private, so the finder
# below sees nothing and reports a layout change that never happened. Dropping the
# clause and evaluating it as a classic script restores the globals it expects.
_TRAILING_EXPORT = re.compile(r"export\s*\{[^}]*\}\s*;?\s*$")


# The minimum the real script needs to get as far as defining its key: found by
# running it until the finder succeeded, not copied from a list of what a
# browser has. Extend it only when the opt-in test against a saved copy fails.
_SHIM = """
globalThis.window = globalThis;
globalThis.self = globalThis;
globalThis.navigator = {appCodeName: 'Mozilla', userAgent: 'Mozilla/5.0', language: 'en-US'};
globalThis.location = %(location)s;
// The 2026-12 build probes the DOM for a devtool-blocker before it builds the key,
// and calls querySelector on it: an empty document that answers "nothing there"
// to every query is enough, while a document that answers with elements is not.
const _node = () => new Proxy(function () {}, {
  get(t, k) {
    if (typeof k === 'symbol' || k === 'then') return undefined;
    if (k === 'length') return 0;
    return _node();
  },
  apply() { return _node(); },
  set() { return true; },
});
globalThis.document = {
  querySelector() { return null; },
  querySelectorAll() { return []; },
  getElementById() { return null; },
  getElementsByTagName() { return []; },
  addEventListener() {},
  removeEventListener() {},
  body: _node(),
  documentElement: _node(),
  head: _node(),
};
globalThis.console = {log() {}, warn() {}, error() {}};
globalThis.setTimeout = function () { return 0; };
globalThis.clearTimeout = function () {};
globalThis.setInterval = function () { return 0; };
globalThis.clearInterval = function () {};
const _b64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
globalThis.btoa = function (s) {
  let out = '';
  for (let i = 0; i < s.length; i += 3) {
    const a = s.charCodeAt(i), b = s.charCodeAt(i + 1), c = s.charCodeAt(i + 2);
    out += _b64[a >> 2] + _b64[((a & 3) << 4) | ((b || 0) >> 4)]
      + (isNaN(b) ? '=' : _b64[((b & 15) << 2) | ((c || 0) >> 6)])
      + (isNaN(c) ? '=' : _b64[c & 63]);
  }
  return out;
};
"""

# Walks every global for a null-prototype object holding {kid, material()} and
# returns the first whose material is the expected size. The same search as the
# extension's SecureKey.kt, so a change on the site breaks both the same way.
_FIND = """
(() => {
  for (const name of Object.getOwnPropertyNames(globalThis)) {
    let holder;
    try { holder = globalThis[name]; } catch (e) { continue; }
    if (!holder || typeof holder !== 'object') continue;
    const proto = Object.getPrototypeOf(holder);
    if (proto !== null && proto !== Object.prototype) continue;
    for (const key of Object.getOwnPropertyNames(holder)) {
      let value;
      try { value = holder[key]; } catch (e) { continue; }
      if (!value || typeof value !== 'object') continue;
      if (typeof value.kid !== 'string' || typeof value.material !== 'function') continue;
      const material = value.material();
      if (material && material.length === %(size)d) {
        return JSON.stringify({kid: value.kid, material: Array.from(material)});
      }
    }
  }
  return null;
})()
"""


def read_key(
    script: str,
    *,
    base_url: str,
    time_limit: float = 20.0,
    memory_limit: int = 64 * 1024 * 1024,
) -> tuple[str, bytes]:
    parts = urlsplit(base_url)
    location = json.dumps(
        {
            "href": base_url + "/",
            "origin": base_url,
            "host": parts.netloc,
            "hostname": parts.hostname or "",
            "protocol": parts.scheme + ":",
            "pathname": "/",
        }
    )
    try:
        ctx = quickjs.Context()
        ctx.set_memory_limit(memory_limit)
        ctx.set_time_limit(time_limit)
        ctx.eval(_SHIM % {"location": location})
    except Exception as exc:
        raise KeyReadError(f"could not start the script engine: {exc}") from exc

    try:
        ctx.eval(_TRAILING_EXPORT.sub("", script))
    except quickjs.JSException as exc:
        # The real script throws after its key exists, so an error alone proves
        # nothing; only the limit tripping means the key may never have been built.
        if "interrupted" in str(exc).lower():
            raise KeyReadError(f"the site's script ran past the {time_limit}s time limit") from exc

    try:
        found = ctx.eval(_FIND % {"size": MATERIAL_SIZE})
    except quickjs.JSException as exc:
        raise KeyReadError(f"searching the script's globals failed: {exc}") from exc
    if not found:
        raise KeyReadError(
            "the site's script defined no key holder of the expected size; "
            "the page's bundle layout has probably changed"
        )
    data = json.loads(found)
    return data["kid"], bytes(data["material"])
