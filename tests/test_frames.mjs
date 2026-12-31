// The frame guard of the animations (stage 66): node --test tests/test_frames.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { FLOW_RATES, SPIN_RATES, due, frameGuard } from '../web/src/lib/frames.js';

/** `n` frames of `ms` each, starting at `from`. -> {changes, t} */
function run(guard, ms, n, from = 0) {
  let t = from, changes = 0;
  for (let i = 0; i < n; i++) { t += ms; if (guard.sample(t)) changes++; }
  return { changes, t };
}

test('a fast page keeps the full rate', () => {
  const g = frameGuard();
  assert.equal(run(g, 16.7, 600).changes, 0);
  assert.equal(g.rate, 30);
});

test('a slow page goes 30 -> 15 -> static, one window each', () => {
  const g = frameGuard({ rates: FLOW_RATES, windowMs: 2000 });
  const a = run(g, 100, 21);
  assert.equal(g.rate, 15);
  run(g, 100, 21, a.t);
  assert.equal(g.rate, 0);
  assert.equal(run(g, 100, 100, 5000).changes, 0);
});

test('a turning globe stops instead of slowing down', () => {
  const g = frameGuard({ rates: SPIN_RATES });
  run(g, 60, 40);
  assert.equal(g.rate, 0);
});

test('a short stall, the warm-up and a hidden tab are not judged', () => {
  const g = frameGuard({ warmMs: 3000 });
  const a = run(g, 200, 14);                       // 2.8 s of loading
  const b = run(g, 16, 300, a.t);
  g.sample(b.t + 60000);                           // the tab was hidden
  run(g, 16, 100, b.t + 60000);
  assert.equal(g.rate, 30);
  const h = frameGuard();
  const c = run(h, 16, 100); run(h, 300, 2, c.t); run(h, 16, 100, c.t + 600);
  assert.equal(h.rate, 30);
});

test('pause forgets the window', () => {
  const g = frameGuard();
  const a = run(g, 100, 15);
  g.pause();
  run(g, 100, 15, a.t + 10);
  assert.equal(g.rate, 30);
});

test('the user\'s own choice wins', () => {
  const g = frameGuard({ rates: SPIN_RATES });
  run(g, 100, 30);
  assert.equal(g.rate, 0);
  g.force();
  assert.equal(g.rate, 30);
  assert.equal(run(g, 500, 100, 10000).changes, 0);
  assert.equal(g.rate, 30);
});

test('a step is due at the rate, never when static', () => {
  assert.equal(due(1033, 1000, 30), true);
  assert.equal(due(1016, 1000, 30), false);
  assert.equal(due(1033, 1000, 15), false);
  assert.equal(due(9999, 0, 0), false);
});
