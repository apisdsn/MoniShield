// Pure logic of the compact Security tables (web/src/securityRows.js, stage 68).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { catList, flagKeys, flagLevel, moreCount, multiAccount, needsVerify, rowTabs, statusList, stepFor, timeCell, upstreamList, urlParts } from '../web/src/securityRows.js';

test('rows shown first and per click: 50, on a phone 5', () => {
  assert.equal(stepFor(false), 50);
  assert.equal(stepFor(true), 5);
});

test('statuses: most frequent first, but a 2xx answer of a dangerous endpoint comes first', () => {
  const counts = { 404: 90, 200: 2, 403: 90 };
  assert.deepEqual(statusList(counts).map(([c]) => c), ['403', '404', '200']);
  assert.deepEqual(statusList(counts, true).map(([c]) => c), ['200', '403', '404']);
  assert.equal(needsVerify({ severity: 2, status_counts: counts }), true);
  assert.equal(needsVerify({ severity: 1, status_counts: counts }), false);
  assert.equal(needsVerify({ severity: 3, status_counts: { 404: 1 } }), false);
});

const ip = (a, asn) => ({ ip: a, asn });
const account = { account: 'a@example.com', fail: 5, ok: 1, fail_ips: [ip('192.0.2.1', 64500)], ok_ips: [ip('198.51.100.1', 64501)],
  flags: ['Dicoba Dari ≥2 IP', 'Sukses Setelah ≥3 Gagal', 'Sukses Dari IP Berbeda'], notes: ['10:00 sukses dari 198.51.100.1'] };

test('account flags: a success comes before "tried from"; same ISP is named', () => {
  assert.deepEqual(flagKeys(account), ['sukses_dari_ip_berbeda', 'sukses_setelah_3_gagal', 'dicoba_dari_2_ip']);
  assert.deepEqual(flagKeys({ ...account, ok_ips: [ip('192.0.2.9', 64500)] }), ['sukses_setelah_3_gagal', 'sukses_dari_ip_berbeda_isp_sama', 'dicoba_dari_2_ip']);
  assert.deepEqual(flagKeys(account).map(flagLevel), [2, 2, 1]);
});

test('multi-account: three different names', () => {
  assert.equal(multiAccount({ accounts: ['a@x.test', 'a@y.test', 'b@x.test'] }), false);
  assert.equal(multiAccount({ accounts: ['a', 'b', 'c'] }), true);
});

test('categories by severity, then count; "+N" counts', () => {
  const sev = (c) => (c === 'high' ? 3 : 1);
  assert.deepEqual(catList({ low: 9, high: 1, mid: 12 }, sev).map(([c]) => c), ['high', 'mid', 'low']);
  assert.deepEqual([0, 1, 7].map(moreCount), [0, 0, 6]);
});

test('time: hours of the log day, dates only when two days are covered', () => {
  assert.deepEqual(timeCell('2026-12-30 05:11', '2026-12-30 06:00', 'en'), { time: '05:11–06:00', dates: false });
  assert.deepEqual(timeCell('2026-12-30 05:11', '2026-12-30 05:11', 'id'), { time: '05.11', dates: false });
  assert.equal(timeCell('2026-12-30 23:00', '2026-12-31 00:00', 'en').dates, true);
  assert.equal(timeCell(null, null, 'en').time, '–');
});

test('upstreams: a real one before "-"', () => {
  assert.deepEqual(upstreamList({ upstreams: ['-', 'shop'] }), ['shop', '-']);
  assert.deepEqual(upstreamList({ upstreams: [] }), ['-']);
});

test('full URL parts', () => {
  assert.deepEqual(urlParts('GET /a b', 'api-80', { 'api-80': 'https://example.com' }), { method: 'GET', path: '/a b', host: 'https://example.com' });
  assert.deepEqual(urlParts('/x', '-', {}), { method: '', path: '/x', host: null });
});

test('tabs of a row', () => {
  const url = { rules: [942100], status_counts: { 200: 1 }, severity: 3, upstreams: [], top_ip: ip('192.0.2.1'), ip_count: 8 };
  const tabs = rowTabs('urls', url);
  assert.deepEqual(tabs.map((t) => [t.id, t.count]), [['rules', 1], ['statuses', 1], ['upstreams', 1], ['sources', 8]]);
  assert.deepEqual(tabs[2].items, ['-']);
  assert.deepEqual(rowTabs('urls', url, { crs: false }).map((t) => t.id), ['statuses', 'upstreams', 'sources']);
  assert.deepEqual(rowTabs('ips', { cats: { a: 1 }, status_counts: { 404: 1, 200: 2 } }).map((t) => [t.id, t.count]), [['categories', 1], ['statuses', 2]]);
  const acc = rowTabs('accounts', account);
  assert.deepEqual(acc.map((t) => [t.id, t.count]), [['fail_ips', 1], ['ok_ips', 1], ['flags', 3]]);
  assert.equal(acc[2].items.length, 3);                 // the event notes are a fact line, not entries
  assert.deepEqual(rowTabs('logins', { accounts: ['a', 'b'] }).map((t) => [t.id, t.count]), [['accounts', 2]]);
});
