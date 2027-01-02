// The menu of the app (web/src/menu.js): every page of state.js has a place, its texts exist in both languages, the
// breadcrumb and the marked entry are right.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { BOTTOM, CONFIG_GROUPS, ICONS, MENU, crumbs, menuKey, menuTab } from '../web/src/menu.js';
import { ADMIN, TABS, parse } from '../web/src/state.js';

const load = (l) => JSON.parse(readFileSync(new URL(`../web/src/i18n/${l}.json`, import.meta.url)));
const dicts = [load('en'), load('id')];
const has = (key) => dicts.every((d) => key in d);
const menuTabs = [...MENU.flatMap((g) => g.tabs), ...BOTTOM.map((b) => b.tab)];
const items = CONFIG_GROUPS.flatMap((g) => g.items);

test('the groups and their order', () => {
  assert.deepEqual(MENU.map((g) => g.id), ['monitor', 'investigate', 'performance', 'infrastructure']);
  assert.deepEqual(MENU.map((g) => g.tabs), [['overview', 'command-center', 'incidents'], ['security', 'root-causes', 'tracing', 'raw-logs'],
    ['trends', 'availability', 'business'], ['servers', 'pods', 'endpoints']]);
  assert.deepEqual(BOTTOM, [{ tab: 'services' }, { tab: 'configuration', admin: true }]);
});

test('every page has a place, and every menu entry opens its page', () => {
  assert.deepEqual(TABS.filter((t) => !menuTabs.includes(t)), []);
  assert.deepEqual(ADMIN.filter((t) => t !== 'configuration' && !items.some((i) => i.tab === t)), []);
  for (const tab of [...menuTabs, ...items.filter((i) => i.tab).map((i) => i.tab)]) assert.equal(parse(`/${tab}`).tab, tab);
  for (const tab of menuTabs) assert.ok(ICONS[tab], tab);
});

test('the Configuration page: five groups, nine dialogs and five pages, each with its texts', () => {
  assert.deepEqual(CONFIG_GROUPS.map((g) => g.id), ['sources', 'analysis', 'alerts', 'access', 'system']);
  assert.deepEqual(items.filter((i) => i.dialog).map((i) => i.dialog).sort(), ['blocklist', 'kafka', 'maxmind', 'notif', 'public', 'retention', 'server', 'smtp', 'storage']);
  assert.equal(items.filter((i) => i.tab).length, 5);
  for (const g of CONFIG_GROUPS) assert.ok(has(`cfg.group.${g.id}`) && has(`cfg.group.${g.id}_text`), g.id);
  for (const i of items) assert.ok(has(i.key) && has(`cfg.item.${i.id}_desc`), i.id);
});

test('menu texts exist in both languages', () => {
  for (const g of MENU) assert.ok(has(`nav.group.${g.id}`), g.id);
  for (const tab of menuTabs) for (const containers of [false, true]) assert.ok(has(menuKey(tab, containers)), tab);
  assert.equal(menuKey('pods', true), 'tab.containers');
});

test('the marked entry: sub-pages mark the entry above them', () => {
  assert.equal(menuTab('service'), 'services');
  assert.equal(menuTab('ip'), 'security');
  for (const tab of ADMIN) assert.equal(menuTab(tab), 'configuration', tab);
  assert.equal(menuTab('overview'), 'overview');
});

test('the breadcrumb', () => {
  assert.deepEqual(crumbs('security'), { group: 'nav.group.investigate', parent: null, key: 'tab.security', text: null });
  assert.deepEqual(crumbs('services'), { group: null, parent: null, key: 'nav.services', text: null });
  assert.deepEqual(crumbs('configuration'), { group: null, parent: null, key: 'nav.config', text: null });
  assert.deepEqual(crumbs('service', 'event-api'), { group: null, parent: { tab: 'services', key: 'nav.services' }, key: null, text: 'event-api' });
  assert.deepEqual(crumbs('ip', '203.0.113.5'), { group: null, parent: { tab: 'security', key: 'tab.security' }, key: null, text: '203.0.113.5' });
  assert.deepEqual(crumbs('admin/users'), { group: null, parent: { tab: 'configuration', key: 'nav.config' }, key: 'menu.users', text: null });
});
