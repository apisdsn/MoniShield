// The part of the search that needs no server (stage 71, lib/GlobalSearch.svelte): pages and settings of menu.js and the
// services of the chosen day, matched in the current language and in English (tests/test_search.mjs). No Svelte, no DOM.
import { BOTTOM, CONFIG_GROUPS, ICONS, MENU, menuKey } from './menu.js';
import { sysName } from './format.js';

export const EMPTY_ROWS = 3;   // pages and services shown before anything is typed
export const TYPED_ROWS = 5;   // most rows of one group

const low = (s) => String(s ?? '').toLowerCase();

/** 0 = a name starts with the text, 1 = a name contains it, 2 = only the group name contains it, null = no match. */
export function rank(q, names, groups = []) {
  const n = names.map(low);
  if (n.some((x) => x.startsWith(q))) return 0;
  if (n.some((x) => x.includes(q))) return 1;
  return groups.some((x) => low(x).includes(q)) ? 2 : null;
}

// the best ranked first, equal ranks keep the menu order
const best = (q, entries, max) => entries.map((e, i) => [rank(q, e.names, e.groups), i, e]).filter(([r]) => r !== null)
  .sort((a, b) => a[0] - b[0] || a[1] - b[1]).slice(0, max).map(([, , e]) => e);

// an entry with a text key: its name and group in the current language (tr) and in English (en)
const named = (tr, en, key, groupKey, more) => ({
  ...more, label: tr(key), names: [tr(key), en(key)], group: groupKey ? tr(groupKey) : '', groups: groupKey ? [tr(groupKey), en(groupKey)] : [],
});

function pages(tr, en, admin, containers) {
  const entry = (tab, group) => named(tr, en, menuKey(tab, containers), group, { id: tab, tab, icon: ICONS[tab] });
  return [...MENU.flatMap((g) => g.tabs.map((tab) => entry(tab, `nav.group.${g.id}`))),
    ...BOTTOM.filter((b) => !b.admin || admin).map((b) => entry(b.tab, null))];
}

const settings = (tr, en) => CONFIG_GROUPS.flatMap((g) => g.items.map((i) =>
  named(tr, en, i.key, `cfg.group.${g.id}`, { id: i.id, tab: i.tab, dialog: i.dialog, icon: i.icon })));

const services = (list) => list.map((s) => ({
  id: s.service, service: s.service, label: sysName(s.service), names: [s.service], groups: [], errors: s.err || 0, icon: 'file',
}));

/** The local groups as [kind, rows], empty ones left out. Settings are for admins and only once something is typed. */
export function localGroups({ q = '', tr, en, admin = false, containers = false, list = [] }) {
  const text = low(q.trim());
  const pick = (entries) => (text ? best(text, entries, TYPED_ROWS) : entries.slice(0, EMPTY_ROWS));
  const out = [['page', pick(pages(tr, en, admin, containers))], ['service', pick(services(list))]];
  if (admin && text) out.push(['setting', best(text, settings(tr, en), TYPED_ROWS)]);
  return out.filter(([, rows]) => rows.length);
}
