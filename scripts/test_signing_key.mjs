// Creates a throwaway key with the code of tools/signing-key.html, and writes what the page
// would hand out into a folder. Only for tests: node scripts/test_signing_key.mjs <folder>
import { readFileSync, writeFileSync } from "node:fs";

const folder = process.argv[2];
const page = readFileSync(new URL("../tools/signing-key.html", import.meta.url), "utf8");
const code = page.match(/<script>([\s\S]*)<\/script>/)[1];

// Just enough of a web page for the buttons.
const elements = {};
globalThis.document = {
  getElementById: id => elements[id] ??= {
    dataset: {}, addEventListener(type, action) { this[type] = action; },
  },
};
globalThis.addEventListener = () => {};

const keyPage = new Function(`${code}; return { result: () => made, openKeyFile, encrypt, toBase64, pem };`)();
await elements.create.click();
const made = keyPage.result();
if (!made) throw new Error(elements.state.textContent);

const mustRefuse = async (what, file, password) => {
  const error = await keyPage.openKeyFile(file, password).then(() => null, reason => reason);
  if (error?.message !== "The password does not fit this file.") {
    throw new Error(`${what}: ${error ? `unclear message "${error.message}"` : "accepted"}`);
  }
};
await mustRefuse("Wrong password", made.file, "WRONG");
// Some wrong passwords seem to work, but give nonsense instead of a key.
const nonsense = await keyPage.encrypt(new Uint8Array(100), made.password);
await mustRefuse("Nonsense", keyPage.pem("ENCRYPTED PRIVATE KEY", nonsense)
  + keyPage.pem("CERTIFICATE", made.cert), made.password);

writeFileSync(`${folder}/SIGNING_KEY`, keyPage.toBase64(made.encrypted));
writeFileSync(`${folder}/SIGNING_KEY_PASSWORD`, made.password);
writeFileSync(`${folder}/key-file`, made.file);
writeFileSync(`${folder}/signing-certificate.pem`, keyPage.pem("CERTIFICATE", made.cert));
console.log(elements.state.textContent);
