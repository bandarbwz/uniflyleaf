import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { wireDigits } from "../otp.js";
import { fields, details } from "../pages/verify.js";
const { JSDOM } = createRequire(import.meta.url)("../../chat/node_modules/jsdom");
test("verification renders all eight provider digits and pastes without truncation", () => {
  const dom = new JSDOM(`<form>${fields}</form>`);
  try {
    const form=dom.window.document.querySelector("form");
    const cells=[...form.querySelectorAll(".otp input")];
    assert.equal(cells.length,8);
    assert.match(details[1],/8-digit/);
    wireDigits(form);
    let prevented=false;
    cells[0].onpaste({preventDefault(){prevented=true},clipboardData:{getData(){return "1234 5678"}}});
    assert.equal(prevented,true);
    assert.equal(cells.map(x=>x.value).join(""),"12345678");
    assert.equal(dom.window.document.activeElement,cells[7]);
    cells[7].value="";
    cells[7].onkeydown({key:"Backspace",preventDefault(){}});
    assert.equal(dom.window.document.activeElement,cells[6]);
    assert.equal(cells[6].value,"");
  } finally {dom.window.close()}
});
