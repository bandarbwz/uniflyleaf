import { test } from "node:test";
import assert from "node:assert/strict";
import { verifyAuthCallback } from "../callback.js";
function fixture(error = null) {
  const calls = [];
  const auth = {
    verifyOtp: async value => { calls.push(["otp", value]); return { error }; },
    exchangeCodeForSession: async value => { calls.push(["pkce", value]); return { error }; },
  };
  return { auth, calls };
}
for (const type of ["email", "recovery"]) test(`${type} link verifies without the originating tab`, async () => {
  const { auth, calls } = fixture();
  const result = await verifyAuthCallback(auth, new URLSearchParams({ token_hash: "fixture-hash", type }), true);
  assert.equal(result, type === "recovery");
  assert.deepEqual(calls, [["otp", { token_hash: "fixture-hash", type }]]);
});
test("Google callback retains PKCE and default non-recovery destination", async () => {
  const { auth, calls } = fixture();
  assert.equal(await verifyAuthCallback(auth, new URLSearchParams({ code: "fixture-code" })), false);
  assert.deepEqual(calls, [["pkce", "fixture-code"]]);
});
test("legacy recovery callback retains recovery destination", async () => {
  const { auth } = fixture();
  assert.equal(await verifyAuthCallback(auth, new URLSearchParams({ code: "fixture-code", flow: "recovery" })), true);
});
for (const query of ["token_hash=x", "token_hash=&type=recovery", "token_hash=x&type=invite", "token_hash=x&type=email&code=y", ""]) {
  test(`invalid callback is rejected before verification: ${query}`, async () => {
    const { auth, calls } = fixture();
    await assert.rejects(verifyAuthCallback(auth, new URLSearchParams(query)));
    assert.deepEqual(calls, []);
  });
}
test("expired or invalid tokens propagate the authentication failure", async () => {
  const failure = Error("Token has expired");
  const { auth } = fixture(failure);
  await assert.rejects(verifyAuthCallback(auth, new URLSearchParams({ token_hash: "fixture-hash", type: "recovery" })), failure);
});
