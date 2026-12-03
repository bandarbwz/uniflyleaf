const assert = require("node:assert/strict");
const {existsSync, readFileSync} = require("node:fs");
const {join} = require("node:path");
const {test} = require("node:test");
const {JSDOM} = require("jsdom");

async function waitFor(find) {
  const deadline = Date.now() + 2500;
  while (Date.now() < deadline) {
    const result = find();
    if (result) return result;
    await new Promise(resolve => setTimeout(resolve, 25));
  }
  throw Error("Timed out waiting for generated Account settings");
}

test("generated chat bundle renders export and password controls only", async t => {
  const chat = join(__dirname, "..");
  const bundle = readFileSync(join(chat, "preview-assets", "chat.js"), "utf8");
  assert.doesNotMatch(bundle, /Delete Account|Check and resume deletion|\/api\/account\/delete/i);
  assert.equal(existsSync(join(chat, "../auth/deletion-state.js")), false);

  const dom = new JSDOM('<main id="root"></main>', {
    url: "http://127.0.0.1/chat/preview.html?demo",
    runScripts: "outside-only",
    pretendToBeVisual: true,
  });
  t.after(() => dom.window.close());
  const browser = dom.window;
  browser.TextEncoder = TextEncoder;
  browser.TextDecoder = TextDecoder;
  browser.matchMedia = () => ({matches: false, addEventListener() {}, removeEventListener() {}});
  browser.ResizeObserver = class { observe() {} disconnect() {} };
  browser.HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  browser.HTMLElement.prototype.scrollIntoView = () => {};
  browser.fetch = () => Promise.reject(Error("Network disabled for generated bundle check"));

  browser.eval(bundle);
  (await waitFor(() => browser.document.querySelector('[aria-label="Account menu"]'))).click();
  (await waitFor(() => browser.document.querySelector(".account-popup button"))).click();
  const dialog = await waitFor(() => browser.document.querySelector("dialog.settings-dialog[open]"));
  assert.match(dialog.textContent, /Export My Data/);
  assert.match(dialog.textContent, /Reset Password/);
  assert.doesNotMatch(dialog.textContent, /Delete Account|Check and resume deletion/i);
});
