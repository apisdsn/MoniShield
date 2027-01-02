// Helpers of the Endpoints page (pages/Endpoints.svelte, docs/14-endpoints.md). Pure: no DOM, no stores; translation, language and
// the site's offset to UTC in minutes come in as arguments.
import { dLabel, hm, num } from './format.js';

export const PILL = { up: 'ok', slow: 2, down: 3, waiting: 1 };   // level of SeverityTag
export const FILTERS = ['up', 'slow', 'down', 'cert'];
export const CERT_WARN = 14;
const COLORS = ['--warn', '--c2', '--c3', '--c4'];

/** Rows of the chosen tile and the search text (name or address). */
export function filterItems(items, filter, query) {
  const q = query.trim().toLowerCase();
  const is = (x) => !filter || (filter === 'cert' ? x.cert?.days !== null && x.cert?.days !== undefined && x.cert.days <= CERT_WARN : x.status === filter);
  return items.filter((x) => is(x) && (!q || `${x.name} ${x.url}`.toLowerCase().includes(q)));
}

/** Colour token per place, the same on every endpoint: this server has its own, collectors take theirs in the order of their id. */
export function placeColors(items) {
  const ids = [...new Set(items.flatMap((x) => x.places).filter((p) => p !== 'monishield'))].sort((a, b) => a - b);
  return { monishield: '--accent', ...Object.fromEntries(ids.map((id, i) => [id, COLORS[i % COLORS.length]])) };
}

export const fromText = (names, tr) => (!names.length ? tr('ep.from_none') : names.length === 1 ? names[0] : tr('ep.from_more', { name: names[0], n: names.length - 1 }));

export function responseText(x, tr, lang) {
  if (x.ms !== null) return `${num(x.ms, lang)} ms`;
  return x.status === 'down' ? tr('ep.no_answer') : '–';
}

/** Uptime: two decimals, "No Data" without checks (the server already rounds down). */
export const uptimeText = (v, tr, lang) => (v === null ? tr('ep.no_data') : `${v.toLocaleString(lang === 'en' ? 'en-US' : 'id-ID', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`);

/** Days of the month bar without a problem (days without data are not counted as a problem). */
export const goodDays = (bars) => bars.filter((b) => b === 'ok' || b === 'none').length;

export const daysText = (days, tr, lang) => (days <= 0 ? tr('ep.cert.expired') : tr(days === 1 ? 'ep.cert.day' : 'ep.cert.days', { n: num(days, lang) }));

/** Certificate column and dialog -> {text, tone: 'err' | 'warn' | 'muted' | ''}. */
export function certCell(x, tr, lang) {
  if (!x.tls) return { text: tr('ep.cert.none'), tone: 'muted' };
  const c = x.cert;
  if (!c) return { text: '–', tone: 'muted' };
  if (c.problem === 'tls_name' || c.problem === 'tls_untrusted') return { text: tr(`ep.cert.${c.problem}`), tone: 'err' };
  if (c.days === null) return { text: tr('ep.cert.tls_expired'), tone: 'err' };
  return { text: daysText(c.days, tr, lang), tone: c.level === 'ok' ? '' : c.level };
}

/** Reason code of a failed check -> sentence. */
export function reasonText(reason, code, expect, tr) {
  if (reason === 'status') return tr('ep.reason_err.status', { code, expect });
  return tr(`ep.reason_err.${reason || 'error'}`);
}

const local = (iso, minutes) => new Date(Date.parse(iso) + minutes * 60e3).toISOString().slice(0, 16).replace('T', ' ');

/** "Today 14:32", else "13 Dec 02:10" (site time). */
export function startText(iso, nowIso, minutes, tr, lang) {
  const t = local(iso, minutes), today = local(nowIso, minutes).slice(0, 10);
  const day = t.slice(0, 10) === today ? tr('ep.today_text') : dLabel(t.slice(0, 10), lang).replace(/ \d{4}$/, '');
  return `${day} ${hm(t, lang)}`;
}

export const dateText = (iso, minutes, lang) => dLabel(local(iso, minutes).slice(0, 10), lang);

/** "28 min", "3 h 12 min", "2 d 3 h". */
export function lastedText(seconds, tr, lang) {
  const m = Math.max(1, Math.round(seconds / 60)), n = (v) => num(v, lang);
  if (m < 60) return tr('ep.dur.m', { m: n(m) });
  if (m < 1440) return m % 60 ? tr('ep.dur.hm', { h: n(Math.floor(m / 60)), m: n(m % 60) }) : tr('ep.dur.h', { h: n(Math.floor(m / 60)) });
  const h = Math.round(m / 60);
  return h % 24 ? tr('ep.dur.dh', { d: n(Math.floor(h / 24)), h: n(h % 24) }) : tr('ep.dur.d', { d: n(h / 24) });
}

/** Labels of the 24-hour chart. */
export const timeLabels = (times, minutes, lang) => times.map((t) => hm(local(t, minutes), lang));

/** The one line under Test Now -> {text, ok}. */
export function testText(r, tr, lang) {
  if (!r.ok) return { ok: false, text: reasonText(r.reason, r.code, r.expect_status, tr) };
  const head = tr('ep.dlg.test_ok', { code: r.code, ms: num(r.ms, lang) });
  if (!r.cert || r.cert.days === null) return { ok: true, text: head };
  return { ok: true, text: `${head}, ${tr('ep.dlg.test_cert', { left: daysText(r.cert.days, tr, lang).toLowerCase() })}` };
}

const FIELDS = { invalid_name: 'name', name_taken: 'name', invalid_url: 'url', url_taken: 'url', address_refused: 'url', no_place: 'places', invalid_place: 'places', invalid_contains: 'contains' };
/** Which field of the dialog an error of the server belongs to (null = the dialog as a whole). */
export const errorField = (e) => (e.code === 'invalid_endpoint' && /status/.test(e.message) ? 'expect' : FIELDS[e.code] || null);
