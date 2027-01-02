// Incidents page (pure, tests/test_incidents.mjs): the server stores `kind` + `params`, the sentences are made here in the chosen
// language. `t` is the translate function of i18n.js (key, params). Times from the API are UTC with Z; they are shown in the
// site's time zone (format.js, tz.js), never the browser's.
import { bytes, dLabel, fLabel, hm, num, utcToLocal } from './format.js';

export const STATES = ['new', 'acknowledged', 'resolved'];
export const STATE_LEVEL = { new: 3, acknowledged: 2, resolved: 'ok' };   // SeverityTag
export const SEVERITY_LEVEL = { critical: 3, warning: 2 };
const ATTACK_NUMBERS = ['atk_req', 'attack_ips', 'login_fail_ips'];
const INGEST_KINDS = ['ingest_failed', 'sync_failed', 'folder_missing', 'backup_failed'];
const SERVER_KINDS = ['disk_full', 'metric_unusual'];

const n1 = (v, lang) => num(v, lang, Number.isInteger(v) ? 0 : 1);
const local = (iso) => utcToLocal(iso) || '';   // 'YYYY-MM-DD HH:MM' of the site
const clock = (iso, lang) => (local(iso) ? hm(local(iso), lang) : '–');
const shortDay = (day, lang) => dLabel(day, lang).replace(/ \d{4}$/, '');

/** "Today 14:32", "Yesterday 22:15", "29 Dec 20:40". `bare`: today is the time alone (timeline). */
export function when(iso, now, t, lang, bare = false) {
  const s = local(iso);
  if (!s) return '–';
  const day = s.slice(0, 10), today = local(now).slice(0, 10), time = hm(s, lang);
  const before = today ? new Date(Date.parse(`${today}T00:00:00Z`) - 86400e3).toISOString().slice(0, 10) : '';
  if (day === today) return bare ? time : t('inc.text.today', { time });
  if (day === before) return t('inc.text.yesterday', { time });
  return `${shortDay(day, lang)} ${time}`;
}

const unit = (t, lang, key, n) => t(n === 1 ? `inc.count.${key}_one` : `inc.count.${key}`, { n: num(n, lang) });

/** Milliseconds -> "28 minutes", "1 hour 50 minutes", "2 days 3 hours" (two units at most). */
export function duration(ms, t, lang) {
  const min = Math.max(0, Math.floor(ms / 60000)), d = Math.floor(min / 1440), h = Math.floor((min % 1440) / 60), m = min % 60;
  const parts = d ? [['day', d], ['hour', h]] : h ? [['hour', h], ['min', m]] : [['min', m]];
  return parts.filter(([, n], i) => n || !i).map(([k, n]) => unit(t, lang, k, n)).join(' ');
}

/** "28 failed checks" for an endpoint, "3 times" for the rest. */
export const repeated = (i, t, lang, count = i.count) => unit(t, lang, i.kind === 'endpoint_down' ? 'checks' : 'times', count);

/** Where it is seen: the key of the source's name. */
export function sourceKey(i) {
  if (i.kind === 'endpoint_down' || i.kind === 'cert_expiring') return 'inc.src.endpoints';
  if (i.kind === 'critical') return 'tab.security';
  if (i.kind === 'spike') return ATTACK_NUMBERS.includes(i.params.what) ? 'tab.security' : 'tab.overview';
  if (INGEST_KINDS.includes(i.kind)) return 'inc.src.ingest';
  return SERVER_KINDS.includes(i.kind) ? 'tab.servers' : 'nav.collectors';
}

/** Icon of the row (lib/Icon.svelte). */
export function icon(i) {
  if (i.kind === 'endpoint_down' || i.kind === 'cert_expiring') return 'check';
  if (i.kind === 'critical' || (i.kind === 'spike' && ATTACK_NUMBERS.includes(i.params.what))) return 'shield';
  if (i.kind === 'spike') return 'alert';
  if (INGEST_KINDS.includes(i.kind)) return 'sync';
  return SERVER_KINDS.includes(i.kind) ? 'server' : 'refresh';
}

const factor = (p, lang) => num(p.value / p.average, lang, 1);
const metricName = (p, t) => t(`inc.metric.${p.name}`);
const machine = (p) => (p.ctr ? `${p.ctr} (${p.host})` : p.host);

export function title(i, t, lang) {
  const p = i.params, m = (key, args) => t(`inc.msg.${key}`, args);
  switch (i.kind) {
    case 'critical': return p.requests === 1 ? m('critical_one') : m('critical', { n: num(p.requests, lang) });
    case 'spike': {
      const what = p.service ?? t(`inc.num.${p.what}`), key = p.service ? 'spike_service' : 'spike_number';
      return p.average ? m(key, { service: what, what, f: factor(p, lang) }) : m(`${key}_new`, { service: what, what, v: num(p.value, lang) });
    }
    case 'folder_missing': return m('folder_missing', { date: fLabel(p.folder, lang) });
    case 'disk_full': return p.pct == null ? m('disk_full_some', p) : m('disk_full', { ...p, pct: num(Math.round(p.pct), lang) });
    case 'metric_unusual': return m('metric_unusual', { what: metricName(p, t), host: machine(p) });
    case 'collector_offline': return m(i.state === 'resolved' && !i.present ? 'collector_was' : 'collector_offline', { name: p.collector });
    case 'endpoint_down': return m('endpoint_down', p);
    case 'cert_expiring':
      if (p.days < 0) return m('cert_expired', p);
      return p.days === 0 ? m('cert_today', p) : m('cert_expiring', { name: p.name, days: unit(t, lang, 'day', p.days) });
    default: return m(i.kind);
  }
}

/** The sentences under the title. */
export function text(i, t, lang) {
  const p = i.params, x = (key, args) => t(`inc.text.${key}`, args), out = [];
  const list = (v) => (v || []).join(', ');
  switch (i.kind) {
    case 'critical':
      out.push(x('critical', { n: num(p.requests, lang), ips: num(p.ips, lang) }));
      if (p.categories?.length) out.push(x('categories', { list: list(p.categories) }));
      break;
    case 'spike': out.push(x(p.service ? 'spike_service' : 'spike_number', { v: num(p.value, lang), avg: n1(p.average ?? 0, lang) })); break;
    case 'ingest_failed':
      if (p.failed) out.push(x('ingest_files', { n: num(p.failed, lang) }));
      if (p.error) out.push(x('ingest_error', { error: p.error }));
      break;
    case 'sync_failed':
      out.push(x('sync_failed'));
      if (p.message) out.push(x('sync_message', { message: String(p.message).replace(/\.$/, '') }));
      if (p.folders?.length) out.push(x('sync_folders', { list: p.folders.map((f) => fLabel(f, lang)).join(', ') }));
      break;
    case 'folder_missing': out.push(x('folder_missing', { date: p.newest && p.newest !== 'None' ? fLabel(p.newest, lang) : '–' })); break;
    case 'backup_failed': out.push(x('backup_failed', { date: p.day ? dLabel(p.day, lang) : '–', error: String(p.error || '').replace(/\.$/, '') })); break;
    case 'disk_full': out.push(x('disk_full', p)); break;
    case 'metric_unusual': {
      if (p.current == null) break;
      const v = (n) => (p.name === 'cpu' ? `${num(Math.round(n), lang)}%` : bytes(n, lang));
      out.push(x('metric_unusual', { what: metricName(p, t), current: v(p.current), low: v(p.low), high: v(p.high) }));
      break;
    }
    case 'collector_offline': out.push(p.since ? x('collector_since', { time: `${shortDay(local(p.since).slice(0, 10), lang)} ${clock(p.since, lang)}` }) : x('collector_none')); break;
    case 'endpoint_down': {
      const why = t(`inc.msg.why_${p.reason || 'error'}`, { code: p.code ?? '–', expect: p.expect_status ?? 200 });
      const places = list((p.places || []).map((s) => (s === 'monishield' ? 'MoniShield' : s)));
      out.push(x(places ? 'endpoint_down' : 'endpoint_down_some', { address: p.address, why: why.startsWith('inc.') ? t('inc.msg.why_error') : why, places }));
      if (p.last_ok_at) out.push(x('endpoint_last', { time: clock(p.last_ok_at, lang), ms: num(p.last_ok_ms, lang) }));
      break;
    }
    case 'cert_expiring': if (p.expires_at) out.push(x('cert', { address: p.address, date: dLabel(local(p.expires_at).slice(0, 10), lang) })); break;
    default: break;
  }
  return out.join(' ');
}

/** The buttons that lead elsewhere: [{key, to}], `to` is a patch for build() of state.js, or {href} for a fixed address. */
export function links(i, admin) {
  const p = i.params, src = i.source || 's3';
  const raw = (to = {}) => ({ key: 'inc.open_raw', to: { tab: 'raw-logs', ...to } });
  const security = { key: 'inc.open_security', to: { tab: 'security', folder: p.folder, source: src } };
  switch (i.kind) {
    case 'endpoint_down': return [{ key: 'inc.open_endpoint', href: `/endpoints#e=${p.endpoint_id}` }, raw()];
    case 'cert_expiring': return [{ key: 'inc.open_endpoint', href: `/endpoints#e=${p.endpoint_id}` }];
    case 'critical': return [security, raw({ folder: p.folder, source: src })];
    case 'spike':
      if (p.service) return [{ key: 'inc.open_service', to: { tab: 'service', service: p.service, folder: p.folder, source: src } }, raw({ folder: p.folder, source: src, svc: p.service })];
      return ATTACK_NUMBERS.includes(p.what) ? [security] : [{ key: 'inc.open_overview', to: { tab: 'overview', folder: p.folder, source: src } }];
    case 'disk_full': case 'metric_unusual': return [{ key: 'inc.open_server', to: { tab: 'servers' } }];
    case 'collector_offline': return admin ? [{ key: 'inc.open_collectors', to: { tab: 'collectors' } }] : [];
    default: return admin ? [{ key: 'inc.open_ingest', to: { tab: 'admin/ingest', source: src } }] : [];
  }
}

const channelName = (c, t) => (c === 'email' ? t('inc.channel.email') : c.charAt(0).toUpperCase() + c.slice(1));
export function channelList(channels, t) {
  const names = (channels || []).map((c) => channelName(c, t));
  return names.length < 2 ? names.join('') : t('inc.and', { a: names.slice(0, -1).join(', '), b: names[names.length - 1] });
}

/** One timeline entry: who did it and what. */
export function eventText(e, i, t, lang) {
  const d = e.detail || {}, m = (key, args) => t(`inc.msg.ev_${key}`, args);
  const checks = i.kind === 'endpoint_down';
  let what;
  if (e.action === 'opened') what = checks && d.count > 1 ? m('opened_checks', { n: repeated(i, t, lang, d.count) }) : m('opened');
  else if (e.action === 'sent') what = m('sent', { channels: channelList(d.channels, t) });
  else if (e.action === 'again') what = m(checks ? 'checked' : 'again', { n: repeated(i, t, lang, d.count) });
  else if (e.action === 'resolved') what = d.note ? m('resolved_note', d) : m(e.who ? 'resolved' : 'cleared');
  else if (e.action === 'reopened') what = m(e.who ? 'reopened' : 'back');
  else what = m(e.action, d);
  return { who: e.who || 'MoniShield', what };
}

/** "What Helped Last Time": the note, who wrote it and the day. */
export const helped = (last, t, lang) => (last ? t('inc.helped_text', { note: last.note.replace(/[.\s]+$/, ''), who: last.who || 'MoniShield', date: shortDay(local(last.at).slice(0, 10), lang) }) : '');
