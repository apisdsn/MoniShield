// The local part of the search (web/src/searchLocal.js): what is listed before and while typing, the ranking, the two
// languages and what a viewer may see.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { CONFIG_GROUPS } from '../web/src/menu.js';
import { localGroups, rank } from '../web/src/searchLocal.js';

const load = (l) => JSON.parse(readFileSync(new URL(`../web/src/i18n/${l}.json`, import.meta.url)));
const dict = { en: load('en'), id: load('id') };
const text = (l) => (key) => { assert.ok(key in dict[l], `${l}: ${key}`); return dict[l][key]; };
const list = [{ service: 'Example-app-1', err: 8 }, { service: 'example-web-1', err: 0 }, { service: 'postgres', err: 1 },
  { service: 'example-worker-1' }, { service: 'example-cron-1' }, { service: 'example-mail-1' }, { service: 'my-example' }];
const find = (q, more = {}) => Object.fromEntries(localGroups({ q, tr: text('en'), en: text('en'), admin: true, list, ...more }));
const ids = (rows = []) => rows.map((r) => r.id);

test('before typing: the first three pages and services, no settings', () => {
  const g = find('  ');
  assert.deepEqual(Object.keys(g), ['page', 'service']);
  assert.deepEqual(ids(g.page), ['overview', 'command-center', 'incidents']);
  assert.deepEqual(ids(g.service), ['Example-app-1', 'example-web-1', 'postgres']);
  assert.deepEqual([g.service[0].label, g.service[0].errors, g.service[1].errors], ['example-app-1', 8, 0]);
  assert.equal(g.page[0].group, 'Monitor');
});

test('starts-with before contains before the group name', () => {
  assert.equal(rank('log', ['Log Formats']), 0);
  assert.equal(rank('log', ['Raw Logs']), 1);
  assert.equal(rank('log', ['Users'], ['Logs']), 2);
  assert.equal(rank('log', ['Users']), null);
  assert.deepEqual(ids(find('example').service), ['Example-app-1', 'example-web-1', 'example-worker-1', 'example-cron-1', 'example-mail-1']);
  assert.deepEqual(ids(find('co').page), ['command-center', 'configuration']);
  assert.deepEqual(ids(find('center').page), ['command-center']);
});

test('a group name finds its entries, at most five, below name matches', () => {
  assert.deepEqual(ids(find('infrastructure').page), ['servers', 'pods', 'endpoints']);
  assert.deepEqual(ids(find('invest').page), ['security', 'root-causes', 'tracing', 'raw-logs']);
  assert.equal(find('a').page.length, 5);
  assert.deepEqual(ids(find('alerts').setting), ['notif', 'smtp']);
});

test('the current language and the English names both match', () => {
  const id = { tr: text('id'), en: text('en') };
  assert.deepEqual(ids(find('overview', id).page), ['overview']);
  assert.deepEqual(ids(find(dict.id['tab.overview'], id).page), ['overview']);
  assert.equal(find('overview', id).page[0].label, dict.id['tab.overview']);
  assert.deepEqual(ids(find(dict.id['nav.group.infrastructure'], id).page), ['servers', 'pods', 'endpoints']);
});

test('container hosts call the Pods page Containers', () => {
  assert.deepEqual(ids(find('containers', { containers: true }).page), ['pods']);
  assert.equal(find('containers').page, undefined);
});

test('viewers never get Settings or Configuration', () => {
  const words = ['', 'config', 'users', 'alerts', 'system', 'e', ...CONFIG_GROUPS.flatMap((g) => g.items).map((i) => dict.en[i.key])];
  for (const q of words) {
    const g = find(q, { admin: false });
    assert.equal(g.setting, undefined, q);
    assert.ok(!ids(g.page).includes('configuration'), q);
  }
  assert.deepEqual(ids(find('config').page), ['configuration']);
});

test('no logs, nothing found', () => {
  assert.equal(find('', { list: [] }).service, undefined);
  assert.deepEqual(find('zzzz'), {});
});
