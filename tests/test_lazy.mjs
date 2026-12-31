// Pages loaded when first needed (stage 66): node --test tests/test_lazy.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { registry, shouldReload } from '../web/src/lib/lazy.js';

test('reload once after a new release, not in a loop', () => {
  assert.equal(shouldReload(null, 1e12), true);
  assert.equal(shouldReload(String(1e12 - 5000), 1e12), false);
  assert.equal(shouldReload(String(1e12 - 61000), 1e12), true);
});

test('a page is imported once, and again after a failure', async () => {
  let calls = 0, fail = true;
  const pages = registry({ a: async () => { calls++; if (fail) throw new Error('gone'); return { default: 'A' }; } });
  assert.equal(pages.cached('a'), null);
  await assert.rejects(pages.load('a'));
  fail = false;
  const [x, y] = await Promise.all([pages.load('a'), pages.load('a')]);
  assert.deepEqual([x, y, calls], ['A', 'A', 2]);
  assert.equal(pages.cached('a'), 'A');
  await pages.load('a');
  assert.equal(calls, 2);
});
