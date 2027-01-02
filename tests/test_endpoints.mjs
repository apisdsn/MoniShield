// Helpers of the Endpoints page (web/src/endpoints.js).  node --test tests/test_endpoints.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { certCell, errorField, filterItems, fromText, lastedText, placeColors, reasonText, responseText, startText, testText, uptimeText } from '../web/src/endpoints.js';

const tr = (key, p = {}) => [key, ...Object.values(p)].join(' ');
const item = (name, status, days = null, places = ['monishield']) => ({ name, url: `https://${name}.example.com/`, status, ms: status === 'down' ? null : 120, tls: true,
  cert: days === null ? null : { days, level: days <= 3 ? 'err' : days <= 14 ? 'warn' : 'ok', problem: null }, places });

test('filter by tile and search', () => {
  const items = [item('app', 'up', 61), item('shop', 'down', 2), item('api', 'slow', 9)];
  assert.deepEqual(filterItems(items, null, '').map((x) => x.name), ['app', 'shop', 'api']);
  assert.deepEqual(filterItems(items, 'down', '').map((x) => x.name), ['shop']);
  assert.deepEqual(filterItems(items, 'cert', '').map((x) => x.name), ['shop', 'api']);
  assert.deepEqual(filterItems(items, null, ' API.EX ').map((x) => x.name), ['api']);
});

test('a collector keeps its colour on every endpoint', () => {
  assert.deepEqual(placeColors([item('a', 'up', null, [7]), item('b', 'up', null, ['monishield', 3, 7])]), { monishield: '--accent', 3: '--warn', 7: '--c2' });
});

test('texts of a row', () => {
  assert.equal(fromText([], tr), 'ep.from_none');
  assert.equal(fromText(['web-01'], tr), 'web-01');
  assert.equal(fromText(['MoniShield', 'web-01', 'db-01'], tr), 'ep.from_more MoniShield 2');
  assert.equal(responseText(item('a', 'up'), tr, 'en'), '120 ms');
  assert.equal(responseText(item('a', 'down'), tr, 'en'), 'ep.no_answer');
  assert.equal(responseText({ ms: null, status: 'waiting' }, tr, 'en'), '–');
  assert.equal(uptimeText(100, tr, 'en'), '100.00%');
  assert.equal(uptimeText(99.47, tr, 'id'), '99,47%');
  assert.equal(uptimeText(null, tr, 'en'), 'ep.no_data');
  assert.deepEqual(certCell({ tls: false }, tr, 'en'), { text: 'ep.cert.none', tone: 'muted' });
  assert.deepEqual(certCell(item('a', 'up', 9), tr, 'en'), { text: 'ep.cert.days 9', tone: 'warn' });
  assert.deepEqual(certCell(item('a', 'up', 1), tr, 'en'), { text: 'ep.cert.day 1', tone: 'err' });
  assert.equal(certCell({ tls: true, cert: { days: null, problem: 'tls_untrusted', level: 'err' } }, tr, 'en').text, 'ep.cert.tls_untrusted');
});

test('outages: start in site time, how long, reason', () => {
  assert.equal(startText('2027-01-02T07:32:00Z', '2027-01-02T08:00:00Z', 420, tr, 'en'), 'ep.today_text 14:32');
  assert.equal(startText('2026-12-12T19:10:00Z', '2027-01-02T08:00:00Z', 420, tr, 'en'), '13 Dec 02:10');
  assert.equal(lastedText(20, tr, 'en'), 'ep.dur.m 1');
  assert.equal(lastedText(28 * 60, tr, 'en'), 'ep.dur.m 28');
  assert.equal(lastedText(3 * 3600 + 12 * 60, tr, 'en'), 'ep.dur.hm 3 12');
  assert.equal(lastedText(2 * 86400, tr, 'en'), 'ep.dur.d 2');
  assert.equal(reasonText('status', 503, 200, tr), 'ep.reason_err.status 503 200');
  assert.equal(reasonText(null, null, 200, tr), 'ep.reason_err.error');
});

test('test result and errors of the dialog', () => {
  assert.deepEqual(testText({ ok: true, code: 200, ms: 182, cert: { days: 61 } }, tr, 'en'), { ok: true, text: 'ep.dlg.test_ok 200 182, ep.dlg.test_cert ep.cert.days 61' });
  assert.deepEqual(testText({ ok: false, reason: 'refused' }, tr, 'en'), { ok: false, text: 'ep.reason_err.refused' });
  assert.equal(errorField({ code: 'url_taken', message: '' }), 'url');
  assert.equal(errorField({ code: 'invalid_endpoint', message: 'The expected status must be 200–299 or 400–599.' }), 'expect');
  assert.equal(errorField({ code: 'internal', message: '' }), null);
});
