import{n as e}from"./rolldown-runtime-stub.js";
// Stands in for the site's polyfill-*.js. Like the real one it signs only if the
// environment is complete, and otherwise returns the request untouched with no
// error: here `atob` decides, as it did against the live script.
if (e(7) !== 7) throw new Error("the runtime import was not inlined");
async function sign(config, adapter) {
  if (typeof atob !== "function" || atob("c2lnbg==") !== "sign") return config;
  await crypto.subtle.importKey("raw", new Uint8Array(32).fill(1), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  await crypto.subtle.importKey("raw", new Uint8Array(32).fill(2), "AES-GCM", false, ["decrypt"]);
  const url = new URL(config.url);
  url.searchParams.set("vrf", "stb.1abc.MACMACMACMACMACM");
  return { ...config, url: url.toString() };
}
export{sign as a};
