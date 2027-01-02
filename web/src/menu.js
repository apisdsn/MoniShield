// The menu of the app (stage 71), in one place: the sidebar, the breadcrumb of the header and the Configuration page read it
// (tests/test_menu.mjs). Pure data and functions: no Svelte, no DOM.

/** Named groups of the menu, top to bottom: {id: text key nav.group.<id>, tabs: pages of state.js}. */
export const MENU = [
  { id: 'monitor', tabs: ['overview', 'command-center', 'incidents'] },
  { id: 'investigate', tabs: ['security', 'root-causes', 'tracing', 'raw-logs'] },
  { id: 'performance', tabs: ['trends', 'availability', 'business'] },
  { id: 'infrastructure', tabs: ['servers', 'pods', 'endpoints'] },
];

/** The two index pages at the bottom of the menu, without a group name. */
export const BOTTOM = [{ tab: 'services' }, { tab: 'configuration', admin: true }];

export const ICONS = {
  overview: 'overview', 'command-center': 'globe', incidents: 'bell', security: 'shield', 'root-causes': 'search', tracing: 'route', 'raw-logs': 'terminal',
  trends: 'trend', availability: 'pulse', business: 'briefcase', servers: 'server', pods: 'box', endpoints: 'check', services: 'file', configuration: 'settings',
};

/** The Configuration page: groups (text keys cfg.group.<id> and .<id>_text) of items. An item is a page (`tab`) or a dialog
 *  (`dialog`, lib/ConfigDialogs.svelte); `id` names its description (cfg.item.<id>_desc). */
export const CONFIG_GROUPS = [
  { id: 'sources', items: [
    { id: 'collectors', tab: 'collectors', key: 'nav.collectors', icon: 'radio' },
    { id: 'storage', dialog: 'storage', key: 'nav.cfg.storage', icon: 'bucket' },
    { id: 'kafka', dialog: 'kafka', key: 'nav.cfg.kafka', icon: 'broker' },
    { id: 'ingest', tab: 'admin/ingest', key: 'menu.ingest', icon: 'upload' },
  ] },
  { id: 'analysis', items: [
    { id: 'logformats', tab: 'admin/log-formats', key: 'nav.cfg.logformats', icon: 'lines' },
    { id: 'analysis', tab: 'admin/analysis', key: 'nav.cfg.analysis', icon: 'settings' },
    { id: 'maxmind', dialog: 'maxmind', key: 'nav.cfg.maxmind', icon: 'globe' },
  ] },
  { id: 'alerts', items: [
    { id: 'notif', dialog: 'notif', key: 'nav.cfg.notif', icon: 'bell' },
    { id: 'smtp', dialog: 'smtp', key: 'nav.cfg.smtp', icon: 'mail' },
  ] },
  { id: 'access', items: [
    { id: 'users', tab: 'admin/users', key: 'menu.users', icon: 'users' },
    { id: 'blocklist', dialog: 'blocklist', key: 'nav.cfg.blocklist', icon: 'ban' },
  ] },
  { id: 'system', items: [
    { id: 'retention', dialog: 'retention', key: 'nav.cfg.retention', icon: 'archive' },
    { id: 'public', dialog: 'public', key: 'nav.cfg.public', icon: 'home' },
    { id: 'server', dialog: 'server', key: 'nav.cfg.server', icon: 'key' },
  ] },
];

const PAGES = CONFIG_GROUPS.flatMap((g) => g.items).filter((i) => i.tab);

/** Text key of a menu entry. On Docker hosts the Pods page is the Containers page. */
export function menuKey(tab, containers = false) {
  if (tab === 'services') return 'nav.services';
  if (tab === 'configuration') return 'nav.config';
  return tab === 'pods' && containers ? 'tab.containers' : `tab.${tab}`;
}

/** The menu entry marked for a page: one service marks Services, a configuration page Configuration, the IP profile Security. */
export function menuTab(tab) {
  if (tab === 'service') return 'services';
  if (tab === 'ip') return 'security';
  return PAGES.some((p) => p.tab === tab) ? 'configuration' : tab;
}

/** Breadcrumb of a page: {group, parent, key, text}. `group` = text key of the menu group (plain text), `parent` = {tab, key}
 *  (a link), then the page itself as a text key (`key`) or as it is (`text`: a service name or an IP). */
export function crumbs(tab, name = null, containers = false) {
  const up = menuTab(tab);
  if (tab === 'service' || tab === 'ip') return { group: null, parent: { tab: up, key: menuKey(up, containers) }, key: null, text: name };
  const page = PAGES.find((p) => p.tab === tab);
  if (page) return { group: null, parent: { tab: 'configuration', key: 'nav.config' }, key: page.key, text: null };
  const group = MENU.find((g) => g.tabs.includes(tab));
  return { group: group ? `nav.group.${group.id}` : null, parent: null, key: menuKey(tab, containers), text: null };
}
