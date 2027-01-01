// Pure logic of the compact Security tables (stage 68): which value a cell shows first, what stands behind "+N" and the
// tabs of the details dialog. No translations and no DOM, so it is tested with node (tests/test_security_rows.mjs).
import { hm } from './format.js';

export const PHONE = '(max-width: 560px)';
/** Rows shown first and added per click: fewer on a phone, where each row is a tall list. */
export const stepFor = (phone) => (phone ? 5 : 50);

const has2xx = (counts) => Object.keys(counts).some((c) => c.startsWith('2'));
/** A dangerous attack endpoint (severity >= 2) that was answered with 2xx: it must be checked. */
export const needsVerify = (row) => row.severity >= 2 && has2xx(row.status_counts);

/** {code: count} -> [[code, count]], the most frequent first; `verify` puts the 2xx codes before the rest. */
export function statusList(counts, verify = false) {
  const ok = (c) => (verify && c.startsWith('2') ? 0 : 1);
  return Object.entries(counts).sort(([a, m], [b, n]) => ok(a) - ok(b) || n - m || a.localeCompare(b));
}

const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const SERIOUS = ['sukses_dari_ip_berbeda', 'sukses_setelah_3_gagal', 'sukses_dari_ip_berbeda_isp_sama', 'dicoba_dari_2_ip'];
const rank = (f) => { const i = SERIOUS.indexOf(f); return i < 0 ? SERIOUS.length : i; };

/** Account flags as label keys, the most serious first. "Success from a different IP" becomes "(same ISP)" when every
 *  successful IP has the ASN of one of the failed IPs. */
export function flagKeys(row) {
  const same = row.ok_ips.length && row.ok_ips.every((ip) => row.fail_ips.some((f) => f.asn && f.asn === ip.asn));
  return row.flags.map((f) => (f === 'Sukses Dari IP Berbeda' && same ? 'sukses_dari_ip_berbeda_isp_sama' : slug(f))).sort((a, b) => rank(a) - rank(b));
}
/** Level of the flag tag: a successful login is a warning, the rest neutral. */
export const flagLevel = (key) => (key.startsWith('sukses') ? 2 : 1);

/** An address tried at least three different accounts (the part before "@"). */
export const multiAccount = (row) => new Set(row.accounts.map((u) => u.split('@')[0])).size >= 3;

/** Categories {name: count} -> [[name, count]], the most severe first, then the most frequent. */
export const catList = (cats, sev) => Object.entries(cats).sort(([a, m], [b, n]) => sev(b) - sev(a) || n - m || a.localeCompare(b));

/** How many entries stand behind the one shown: the "+N" of a cell (0 = no button). */
export const moreCount = (total) => Math.max(0, total - 1);

/** Time column: 'HH:MM–HH:MM' of the log day. `dates` is true when the range covers two days (shown below the time). */
export function timeCell(first, last, lang) {
  const a = first || last, b = last || first;
  if (!a) return { time: '–', dates: false };
  return { time: a === b ? hm(a, lang) : `${hm(a, lang)}–${hm(b, lang)}`, dates: a.slice(0, 10) !== b.slice(0, 10) };
}

/** Full address of an endpoint on one upstream: parts of 'METHOD /path' around the host (null when it is not configured). */
export function urlParts(methodPath, upstream, hosts) {
  const i = methodPath.indexOf(' ');
  return { method: i > 0 ? methodPath.slice(0, i) : '', path: i > 0 ? methodPath.slice(i + 1) : methodPath, host: hosts[upstream] || null };
}

/** Upstreams of an endpoint, the real ones before "-" (rejected at the ingress). */
export const upstreamList = (row) => (row.upstreams.length ? [...row.upstreams].sort((a, b) => (a === '-') - (b === '-')) : ['-']);

/** Tabs of the details dialog of a row: [{id, items, count}]. kind: 'urls' | 'ips' | 'accounts' | 'logins'.
 *  `count` differs from the items only for the source IPs of an endpoint: the row knows the top address and how many there are. */
export function rowTabs(kind, row, { crs = true, sev = () => 1 } = {}) {
  const tab = (id, items, count = items.length) => ({ id, items, count });
  if (kind === 'urls') return [
    ...(crs ? [tab('rules', row.rules)] : []),
    tab('statuses', statusList(row.status_counts, needsVerify(row))),
    tab('upstreams', upstreamList(row)),
    tab('sources', row.top_ip ? [row.top_ip] : [], row.top_ip ? Math.max(row.ip_count, 1) : 0),
  ];
  if (kind === 'ips') return [tab('categories', catList(row.cats, sev)), tab('statuses', statusList(row.status_counts))];
  if (kind === 'accounts') return [tab('fail_ips', row.fail_ips), tab('ok_ips', row.ok_ips),
    tab('flags', flagKeys(row))];
  return [tab('accounts', row.accounts)];
}
