// The browser side of the encrypted answers (web/src/wire.js): node --test tests/test_wire_browser.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { gzipSync } from 'node:zlib';
import { open } from '../web/src/wire.js';

// what monishield/interfaces/api/wire.py sends: nonce + AES-GCM of the (gzipped) JSON, bound to "resp METHOD /path"
async function seal(key, method, path, data) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: new TextEncoder().encode(`resp ${method} ${path}`) }, key, data);
  return new Uint8Array([...iv, ...new Uint8Array(ct)]).buffer;
}

test('an answer is opened plain and gzipped', async () => {
  const k = { key: await crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']) };
  const value = { rows: Array.from({ length: 200 }, (_, i) => ({ n: i, text: 'línea' })) };
  const json = new TextEncoder().encode(JSON.stringify(value));
  assert.deepEqual(await open(k, 'GET', '/api/v1/meta?source=kafka', await seal(k.key, 'GET', '/api/v1/meta', json)), value);
  assert.deepEqual(await open(k, 'GET', '/api/v1/meta', await seal(k.key, 'GET', '/api/v1/meta', gzipSync(json)), true), value);
});
