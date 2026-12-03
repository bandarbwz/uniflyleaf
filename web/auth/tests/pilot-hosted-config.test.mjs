import test from "node:test";
import assert from "node:assert/strict";
import {validateHostedPilotConfig} from "../pilot-hosted-session.js";

const config = {
  origin: "https://stage.example.test", environment: "staging",
  project_ref: "abcdefghijklmnopqrst",
  supabase_url: "https://abcdefghijklmnopqrst.supabase.co",
  publishable_key: "sb_publishable_SYNTHETIC_ONLY",
};
test("hosted auth client cannot reuse mixed origin, project, or privileged key", () => {
  assert.equal(validateHostedPilotConfig(config, config.origin), config);
  for (const fields of [
    {origin: "https://foo.example.test"}, {supabase_url: "https://foo.example.test"},
    {publishable_key: "sb_secret_DO_NOT_USE"}, {supabase_url: config.supabase_url + "/"},
    {authorization: "unexpected"}, {environment: "mock"},
  ]) assert.throws(() => validateHostedPilotConfig({...config, ...fields}, config.origin), /unavailable/);
  assert.throws(() => validateHostedPilotConfig(config, "http://127.0.0.1:9999"), /unavailable/);
});

test('Vercel serves both URL styles for each public Pilot page', async () => {
  const config = JSON.parse(await (await import('node:fs/promises'))
    .readFile(new URL('../../vercel.json', import.meta.url), 'utf8'));
  const routes = new Map(config.rewrites.map(({source, destination}) => [source, destination]));
  for (const path of ['login', 'register', 'verify-registration', 'recover',
    'reset-password', 'admin', 'access', 'apply', 'onboarding', 'platform',
    'admin/invitation', 'join', 'chat']) {
    const canonical = '/pilot/' + path;
    assert.match(routes.get(canonical) || '', /^\/pilot\/hosted-assets\/[\w-]+\.html$/);
    assert.equal(routes.get(canonical + '/'), routes.get(canonical));
  }
  for (const path of ['dev', 'local-auth', 'local']) {
    assert.equal(routes.has('/pilot/' + path + '/'), false);
  }
});
