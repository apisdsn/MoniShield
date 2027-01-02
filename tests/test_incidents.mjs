// Incidents page helpers (web/src/incidents.js): titles and texts from kind + params, times, durations, links, timeline lines.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { when, duration, repeated, sourceKey, icon, title, text, links, eventText, helped, channelList } from '../web/src/incidents.js';
import { parse, build } from '../web/src/state.js';
import { setTimezone } from '../web/src/tz.js';

setTimezone({ minutes: 0, label: 'UTC' });
const DICT = Object.fromEntries(['en', 'id'].map((l) => [l, JSON.parse(readFileSync(new URL(`../web/src/i18n/${l}.json`, import.meta.url)))]));
const tr = (lang) => (key, args = {}) => {
  assert.ok(key in DICT[lang], `missing ${lang} text ${key}`);
  return DICT[lang][key].replace(/\{(\w+)\}/g, (m, k) => (k in args ? args[k] : m));
};
const t = tr('en');
const NOW = '2026-12-30T15:00:00Z';
const inc = (kind, params = {}, more = {}) => ({ kind, params, source: 's3', count: 1, state: 'new', present: true, ...more });

test('times: today, yesterday, an older day; the timeline shows today as the time alone', () => {
  assert.equal(when('2026-12-30T14:32:00Z', NOW, t, 'en'), 'Today 14:32');
  assert.equal(when('2026-12-29T22:15:00Z', NOW, t, 'en'), 'Yesterday 22:15');
  assert.equal(when('2026-12-20T09:00:00Z', NOW, t, 'en'), '20 Dec 09:00');
  assert.equal(when('2026-12-30T14:34:00Z', NOW, t, 'en', true), '14:34');
  assert.equal(when(null, NOW, t, 'en'), '–');
});

test('durations use two units at most, in both languages', () => {
  const min = 60000;
  assert.deepEqual([0, 1, 28, 60, 110, 415, 1440, 3075].map((m) => duration(m * min, t, 'en')),
    ['0 minutes', '1 minute', '28 minutes', '1 hour', '1 hour 50 minutes', '6 hours 55 minutes', '1 day', '2 days 3 hours']);
  assert.equal(duration(110 * min, tr('id'), 'id'), '1 jam 50 menit');
});

test('repeats: failed checks for an endpoint, times for the rest', () => {
  assert.equal(repeated(inc('endpoint_down', {}, { count: 28 }), t, 'en'), '28 failed checks');
  assert.equal(repeated(inc('critical', {}, { count: 3 }), t, 'en'), '3 times');
  assert.equal(repeated(inc('critical'), t, 'en'), '1 time');
});

const SAMPLES = [
  inc('critical', { folder: '2026-12-30', requests: 37, ips: 4, categories: ['Path Traversal'] }),
  inc('spike', { folder: '2026-12-30', service: 'auth-service', value: 412, average: 98, days: 7 }),
  inc('spike', { folder: '2026-12-30', what: 'attack_ips', value: 9, average: 0, days: 7 }),
  inc('ingest_failed', { failed: 2, error: 'OSError' }),
  inc('sync_failed', { errors: 1, folders: ['2026-12-30'], message: 'timeout.' }),
  inc('folder_missing', { folder: '2026-12-30', newest: '2026-12-29' }),
  inc('backup_failed', { day: '2026-12-30', error: 'OSError' }),
  inc('disk_full', { collector: 'db-01', host: 'db-01', mount: '/', pct: 93.2 }),
  inc('disk_full', { collector: 'db-01', host: 'db-01', mount: '/', pct: null }),
  inc('metric_unusual', { host: 'web-01', ctr: 'api', name: 'mem_used', current: 2e9, low: 1e8, high: 5e8 }),
  inc('collector_offline', { collector: 'win-erp', since: '2026-12-30T08:00:00Z' }),
  inc('endpoint_down', { endpoint_id: 7, name: 'Payments', address: 'http://payments.internal:8080/health', places: ['docker-host-01'], reason: 'refused', last_ok_at: '2026-12-30T14:31:00Z', last_ok_ms: 48 }),
  inc('cert_expiring', { endpoint_id: 8, name: 'Website', address: 'https://www.example.com', days: 2, expires_at: '2027-01-01T12:00:00Z' }),
];

test('every kind has a title, a text, a source, an icon in both languages, with nothing left unfilled', () => {
  for (const lang of ['en', 'id']) {
    for (const i of SAMPLES) {
      for (const s of [title(i, tr(lang), lang), text(i, tr(lang), lang), tr(lang)(sourceKey(i))]) {
        assert.ok(s && !/\{|\}|undefined|NaN|inc\./.test(s), `${lang} ${i.kind}: ${s}`);
      }
      assert.ok(icon(i));
    }
  }
  assert.equal(title(SAMPLES[0], t, 'en'), 'Critical attacks rose to 37 requests');
  assert.equal(title(SAMPLES[1], t, 'en'), 'Errors of auth-service are 4.2 times the average');
  assert.equal(title(SAMPLES[7], t, 'en'), 'Disk / on db-01 is 93% full');
  assert.equal(title(SAMPLES[12], t, 'en'), 'The certificate of Website expires in 2 days');
  assert.equal(text(SAMPLES[11], t, 'en'), 'http://payments.internal:8080/health refuses the connection when checked from docker-host-01. The last good answer was at 14:31, in 48 ms.');
  assert.equal(title({ ...SAMPLES[10], state: 'resolved', present: false }, t, 'en'), 'Collector win-erp was offline');
});

test('links lead to the page of the problem with its folder and source; admin pages only for admins', () => {
  const hrefs = (i, admin = true) => links(i, admin).map((l) => l.href || build({ service: null, folder: null, module: null, ...l.to }));
  assert.deepEqual(hrefs(SAMPLES[0]), ['/security?folder=2026-12-30', '/raw-logs?folder=2026-12-30']);
  assert.deepEqual(hrefs({ ...SAMPLES[1], source: 'kafka' }), ['/services/auth-service?folder=2026-12-30&source=kafka', '/raw-logs?folder=2026-12-30&source=kafka#svc=auth-service']);
  assert.deepEqual(hrefs(SAMPLES[2]), ['/security?folder=2026-12-30']);
  assert.deepEqual(hrefs(SAMPLES[7]), ['/servers']);
  assert.deepEqual(hrefs(SAMPLES[10]), ['/collectors']);
  assert.deepEqual(hrefs(SAMPLES[10], false), []);
  assert.deepEqual(hrefs(SAMPLES[3], false), []);
  assert.deepEqual(hrefs(SAMPLES[3]), ['/admin/ingest']);
  assert.deepEqual(hrefs(SAMPLES[11]), ['/endpoints#e=7', '/raw-logs']);
  assert.deepEqual(hrefs(SAMPLES[12]), ['/endpoints#e=8']);
});

test('the address of one incident', () => {
  assert.equal(parse('/incidents#i=12').incident, 12);
  assert.equal(parse('/incidents#i=x').incident, undefined);
  assert.equal(parse('/servers#i=12').incident, undefined);
  assert.equal(build({ tab: 'incidents', incident: 12, service: null, folder: null, module: null }), '/incidents#i=12');
});

test('timeline lines: MoniShield or the person, what was done', () => {
  const down = inc('endpoint_down', {}, { count: 28 });
  const line = (e, i = down) => { const x = eventText(e, i, t, 'en'); return `${x.who} ${x.what}`; };
  assert.equal(line({ action: 'opened', detail: { count: 2 } }), 'MoniShield opened this incident after 2 failed checks');
  assert.equal(line({ action: 'opened', detail: { count: 1 } }, inc('critical')), 'MoniShield opened this incident');
  assert.equal(line({ action: 'sent', detail: { channels: ['telegram', 'email'] } }), 'MoniShield sent the alert to Telegram and email');
  assert.equal(line({ action: 'again', detail: { count: 28 } }), 'MoniShield checked again: 28 failed checks');
  assert.equal(line({ action: 'again', detail: { count: 3 } }, inc('critical')), 'MoniShield counted this alert again: 3 times');
  assert.equal(line({ action: 'acknowledged', who: 'Budi' }), 'Budi acknowledged this incident');
  assert.equal(line({ action: 'note', who: 'Budi', detail: { note: '<b>x</b>' } }), 'Budi wrote: <b>x</b>');
  assert.equal(line({ action: 'resolved' }), 'MoniShield resolved this incident, the problem is gone');
  assert.equal(line({ action: 'resolved', who: 'Rina', detail: { note: 'restarted' } }), 'Rina resolved this incident: restarted');
  assert.equal(line({ action: 'reopened' }), 'MoniShield reopened this incident, the problem is back');
  assert.equal(channelList(['discord', 'slack', 'telegram'], t), 'Discord, Slack and Telegram');
  assert.equal(helped({ note: 'Restarting the container.', who: 'Rina', at: '2026-12-13T08:00:00Z' }, t, 'en'), 'Restarting the container, by Rina on 13 Dec.');
  assert.equal(helped(null, t, 'en'), '');
});
