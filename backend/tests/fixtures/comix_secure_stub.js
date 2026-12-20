// Stands in for the site's secure-*.js: an ES module that leaves a
// {kid, material()} holder on a null-prototype global and throws afterwards,
// as the real script does once its key exists.
const holder = Object.create(null);
holder.entry = {
  kid: "tst",
  material() {
    const bytes = new Uint8Array(1088);
    for (let i = 0; i < bytes.length; i++) bytes[i] = i % 256;
    return bytes;
  },
};
globalThis.__comixStub = holder;
const late = undefined;
late();
export { holder as h };
