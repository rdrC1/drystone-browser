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

const keyPage = new Function(`${code}; return { result: () => made, openKeyFile, toBase64, pem };`)();
await elements.create.click();
const made = keyPage.result();
if (!made) throw new Error(elements.state.textContent);

let refused = false;
await keyPage.openKeyFile(made.file, "WRONG").catch(() => { refused = true; });
if (!refused) throw new Error("A wrong password was accepted.");

writeFileSync(`${folder}/SIGNING_KEY`, keyPage.toBase64(made.encrypted));
writeFileSync(`${folder}/SIGNING_KEY_PASSWORD`, made.password);
writeFileSync(`${folder}/signing-certificate.pem`, keyPage.pem("CERTIFICATE", made.cert));
console.log(elements.state.textContent);
