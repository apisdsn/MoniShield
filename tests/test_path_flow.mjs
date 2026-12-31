// Stage 64: the sums of the map filter and the lines of the Path of a Request (web/src/pathFlow.js).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as p from '../web/src/pathFlow.js';
import { compactNum, share } from '../web/src/format.js';

const cells = [];
const add = (cc, module, counts) => p.LAYERS.forEach((l, i) => counts[i] && cells.push([cc, l, module, counts[i]]));
add('ID', 'orders', [64, 0, 612, 388, 104, 83000]);
add('US', 'auth', [412, 0, 148, 231, 19, 17600]);
add('SG', 'pay', [88, 0, 44, 62, 12, 8920]);
add('NL', 'catalog', [506, 0, 132, 174, 6, 4386]);
for (const [i, cc] of ['DE', 'CN', 'IN', 'RU', 'JP', 'BR'].entries()) add(cc, 'media', [10, 0, 5, 5, 1, 3000 - i * 100]);
add(null, 'search', [0, 0, 0, 2, 0, 40]);
const all = cells.reduce((a, c) => a + c[3], 0);

test('the country panel adds up to what is shown', () => {
  for (const layer of [null, ...p.LAYERS]) {
    const r = p.countryRows(cells, { layer });
    assert.equal(r.rows.reduce((a, x) => a + x.n, 0) + r.other + r.unlocated, p.total(cells, { layer }));
    assert.equal(r.sum, p.total(cells, { layer }));
    assert.deepEqual(r.rows.map((x) => x.cc), ['ID', 'US', 'SG', 'NL', 'DE', 'CN', 'IN', 'RU']);   // the order does not change with the layer
  }
});

test('a chosen country outside the busiest takes the last place; Other = the rest', () => {
  assert.deepEqual(p.topCountries(cells, 4, 'BR'), ['ID', 'US', 'SG', 'BR']);
  const r = p.countryRows(cells, { chosen: 'BR' });
  assert.equal(r.rows.at(-1).cc, 'BR');
  assert.equal(p.total(cells, { country: p.OTHER, listed: p.countryRows(cells).listed }), p.countryRows(cells).other);
});

test('layers, chips and services are sums of the same cells', () => {
  const c = p.layerCounts(cells);
  assert.equal(c.total, all);
  assert.equal(c.findings, all - c.by.ok);
  assert.equal(p.chips(cells).reduce((a, x) => a + x.n, 0), all);
  assert.equal(p.chips(cells).length, 5);
  const s = p.services(cells);
  assert.equal(s.length, 5);
  assert.equal(s.reduce((a, x) => a + x.n, 0), c.by.ok);
  assert.equal(p.services(cells, 'NL').reduce((a, x) => a + x.n, 0), p.layerCounts(cells, 'NL').by.ok);
});

test('split: one line at least for each size, the sum is exact', () => {
  assert.deepEqual(p.split([1000000, 1, 0, 1], 36), [34, 1, 0, 1]);
  assert.deepEqual(p.split([0, 0], 36), [0, 0]);
  assert.equal(p.split([1, 1, 1, 1, 1, 1], 36).reduce((a, b) => a + b), 36);
});

const chipLayers = (list, chosen) => list.map((c) => p.LAYERS.map((l) => cells.filter((x) => x[1] === l && c.set(x[0]) && (!chosen || x[0] === chosen)).reduce((a, x) => a + x[3], 0)));

test('36 lines, at least one per finding, from the country with the most of it', () => {
  const list = p.chips(cells), layers = chipLayers(list);
  const lines = p.strands(list.map((c) => c.n), layers, p.services(cells).map((s) => s.n));
  assert.equal(lines.length, p.STRANDS);
  p.LAYERS.forEach((l, li) => assert.equal(lines.some((s) => s.layer === li), l !== 'limit', l));
  const attack = lines.filter((s) => s.layer === 0);
  assert.equal(attack[0].chip, 3);   // NL has the most attacks
  assert.ok(lines.filter((s) => s.layer === 5).every((s) => s.service !== null));
});

test('a chosen country sends every line from its box', () => {
  const list = p.chips(cells, 'NL'), layers = chipLayers(list, 'NL');
  const nl = list.findIndex((c) => c.id === 'NL');
  const lines = p.strands(list.map((c) => (c.id === 'NL' ? c.n : 0)), layers, p.services(cells, 'NL').map((s) => s.n));
  assert.equal(lines.length, p.STRANDS);
  assert.ok(lines.every((s) => s.chip === nl));
});

test('only findings, or nothing at all', () => {
  const lines = p.strands([3], [[1, 0, 1, 1, 0, 0]], []);
  assert.equal(lines.length, p.STRANDS);
  assert.ok(lines.every((s) => s.layer < 5));
  assert.deepEqual(p.strands([0], [[0, 0, 0, 0, 0, 0]], []), []);
  assert.equal(p.perLine(131204), 3640);
  assert.equal(p.perLine(20), 1);
});

test('compact numbers and shares', () => {
  assert.equal(compactNum(5204, 'en'), '5,204');
  assert.equal(compactNum(84320, 'en'), '84.3k');
  assert.equal(compactNum(18000, 'en'), '18k');
  assert.equal(compactNum(84320, 'id'), '84,3 rb');
  assert.equal(compactNum(2500000, 'en'), '2.5M');
  assert.equal(share(0, 10, 'en'), '0%');
  assert.equal(share(1, 100000, 'en'), '<0.1%');
  assert.equal(share(158, 4508, 'en'), '3.5%');
  assert.equal(share(84320, 131204, 'id'), '64%');
});
