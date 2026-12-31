<!-- Security (DRD §3.4, inv. §2.4): 8 KPIs (4 + 4, U5), "Temuan utama" (9 rules, components + dictionary), 6 charts, 5 tables,
     footnotes. One request: GET /api/v1/folders/{folder}/security (first-page tables included in the response).
     Stage 21: data.scheme = 'crs' (default) -> category = "CAPEC/CRS family" (e.g. '242/xss'), severity from the CRS
     rule, "Aturan" column holds the CRS ID, the footnote names CRS + version + the request parts inspected;
     'legacy' -> old-system rule view. All data text is rendered as text.
     Stage 68: the tables are compact (one row height, one value per cell); the rest is in a details dialog per row. -->
<script>
  import BlocklistDialog from '../lib/BlocklistDialog.svelte';
  import { lang, t } from '../i18n.js';
  import { api, withSource } from '../api.js';
  import { num, tRange, dLabel } from '../format.js';
  import { route } from '../state.js';
  import Kpi from '../lib/Kpi.svelte';
  import ChartCard from '../lib/ChartCard.svelte';
  import HBar from '../lib/HBar.svelte';
  import DataTable from '../lib/DataTable.svelte';
  import Note from '../lib/Note.svelte';
  import Findings from '../lib/Findings.svelte';
  import { site, ownNetwork } from '../site.js';
  import { TZ } from '../tz.js';
  import { PHONE, stepFor, needsVerify, statusList, flagKeys, flagLevel, multiAccount, catList, moreCount, timeCell, upstreamList, urlParts, rowTabs } from '../securityRows.js';
  import Skeleton from '../lib/Skeleton.svelte';
  import ErrorState from '../lib/ErrorState.svelte';

  let { folder, hosts = {}, reloadKey = 0, onready = null } = $props();
  let data = $state.raw(null), busy = $state(false), error = $state(null);
  let seq = 0;

  async function load() {
    const my = ++seq;
    busy = true; error = null; onready?.(false);
    try {
      const j = await api.get(`/api/v1/folders/${encodeURIComponent(folder)}/security`);
      if (my === seq) data = j;
    } catch (e) {
      if (my === seq) error = e;
    } finally {
      if (my === seq) { busy = false; onready?.(true); }
    }
  }
  $effect(() => { void [folder, reloadKey]; if (folder) load(); });

  // labels (translated, DRD §6.3): attack categories, account flags
  const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
  const crs = $derived(data?.scheme === 'crs');
  // CRS: "<CAPEC name> · <family>" — the family is written when it adds information (e.g. CAPEC-242 Code injection · XSS)
  const NO_FAMILY = new Set(['66/sqli', '63/xss', '126/lfi', '253/rfi', '664/ssrf', '310/reputation-scanner']);
  const cat = (c) => {
    if (!crs) return $t(`cat.${slug(c)}`);
    const [id, fam] = c.split('/');
    return NO_FAMILY.has(c) || !fam ? $t(`capec.${id}`) : `${$t(`capec.${id}`)} · ${$t(`fam.${slug(fam)}`)}`;
  };
  const capecId = (c) => `CAPEC-${c.split('/')[0]}`;
  const SEV = { 'Log4Shell / RCE': 3, 'SQL Injection': 3, 'Path Traversal / LFI': 3, XSS: 3, 'Probe file sensitif': 2, 'Scan CMS / WordPress': 2, 'Probe PHP / CGI': 2 };
  const sevCrs = $derived(Object.fromEntries((data?.by_category || []).map(([c, , v]) => [c, v])));
  const sev = (c) => (crs ? sevCrs[c] || 1 : SEV[c] || 1);
  const sevTok = (s) => (s === 3 ? '--err' : s === 2 ? '--warn' : '--neutral');
  const statusText = (sc) => Object.entries(sc).sort(([a], [b]) => a.localeCompare(b)).map(([c, n]) => `${c}×${n}`).join(' ');   // old form "200×3 401×1"
  const org = (o) => (o === 'Unknown' || o === 'Tidak diketahui' ? $t('sec.unknown_owner') : o);   // 'Tidak diketahui': servers before 2026-10-30
  const uniq = (a) => [...new Set(a)];

  // Key findings (order and content as in the old one)
  const findings = $derived.by(() => {
    if (!data) return [];
    const f = data.findings, k = data.kpi, T = data.tables;
    const urls = T['attack-urls'], full = !crs && urls.rows.length >= urls.total;     // old rules + full list -> exactly the old order
    const rowsOf = (c) => urls.rows.filter((r) => r.category === c);
    const out = [];
    if (f.log4shell) {
      const rs = rowsOf('Log4Shell / RCE');
      out.push({ key: 'log4shell', b: {}, t: { n: num(f.log4shell.hits, $lang),
        ips: (full ? uniq(rs.map((r) => r.top_ip.ip)) : f.log4shell.ips).join(', '),
        ups: (full ? uniq(rs.flatMap((r) => r.upstreams)) : f.log4shell.upstreams).join(', ') } });
    }
    for (const c of f.by_critical_category) {
      const rs = rowsOf(c.category);
      out.push({ key: 'critical', b: { cat: cat(c.category) }, t: { n: num(c.hits, $lang),
        ips: (full ? uniq(rs.map((r) => r.top_ip.ip)) : c.ips).join(', '),
        statuses: (full ? uniq(rs.map((r) => statusText(r.status_counts))) : c.statuses).join(', ') } });
    }
    if (f.rancher_probe_hits) out.push({ key: 'rancher', b: {}, t: { n: num(f.rancher_probe_hits, $lang) } });
    if (k.attack_urls_2xx) out.push({ key: 'ok2xx', b: { n: num(k.attack_urls_2xx, $lang) }, t: {} });
    if (f.cloud_owners.length) {
      const ips = T['attack-ips'], fullIp = ips.rows.length >= ips.total;
      const CLOUD = /CLOUD|OCEAN|AMAZON|AWS|AZURE|MICROSOFT|HETZNER|OVH|LINODE|VULTR|ALIBABA|TENCENT|HOSTING|DATACENTER/i;
      const owners = fullIp && !crs ? uniq(ips.rows.filter((r) => Object.keys(r.cats).some((c) => sev(c) >= 2)).map((r) => r.ip.org || 'Unknown').filter((o) => CLOUD.test(o)))
                            : f.cloud_owners;
      out.push({ key: 'cloud', b: {}, t: { owners: owners.map(org).join(', ') } });
    }
    if (f.own_network_login_ips.length) out.push({ key: 'own_network', b: { n: num(f.own_network_login_ips.length, $lang) }, t: { ips: f.own_network_login_ips.join(', ') } });
    if (f.multi_account_ips.length) out.push({ key: 'stuffing', b: { n: num(f.multi_account_ips.length, $lang) }, t: { ips: f.multi_account_ips.join(', ') } });
    if (f.accounts_other_ip.length) {
      const ac = T.accounts, fullAc = ac.rows.length >= ac.total;
      const list = fullAc ? ac.rows.filter((r) => r.flags.includes('Sukses Dari IP Berbeda')).map((r) => r.account) : f.accounts_other_ip;
      out.push({ key: 'other_ip', b: { n: num(list.length, $lang) }, t: { accounts: list.join(', ') } });
    }
    if (k.resets) out.push({ key: 'resets', b: { n: num(k.resets, $lang) }, t: {} });
    return out;
  });

  // ---- compact tables (stage 68) ----
  // event note "<time> sukses dari <ip>" (old data, Indonesian sentence) -> bilingual
  const noteText = (n) => { const m = /^(.+) sukses dari (.+)$/.exec(n); return m ? $t('sec.note_ok_from', { time: m[1], ip: m[2] }) : n; };   // time as is (WIB, like the old one)
  const phoneQuery = window.matchMedia(PHONE);
  let phone = $state(phoneQuery.matches);
  $effect(() => {
    const f = (e) => (phone = e.matches);
    phoneQuery.addEventListener('change', f);
    return () => phoneQuery.removeEventListener('change', f);
  });
  const step = $derived(stepFor(phone));

  const PRIVATE = /^(10\.|127\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/;
  // network of an address: "AS… · CC · owner" (or private); `own` = the site's own network tag, written first
  const network = (ip) => ({
    text: ip.org ? `${ip.asn ? `AS${ip.asn} · ` : ''}${ip.cc} · ${ip.org}` : PRIVATE.test(ip.ip) ? $t('ip.private') : '',
    own: ownNetwork($site, ip.org) ? $t('ip.own_network') : null,
  });
  const ipCell = (ip, x = {}) => {
    if (!ip?.ip) return { main: '–', ...x };
    const n = network(ip);
    return { main: ip.ip, ip: ip.ip, sub: n.text || n.own, own: n.text ? n.own : null, ...x };
  };
  const tabName = (id) => $t(`sec.tab.${id}`);
  const more = (total, tab) => ({ more: moreCount(total), tab, moreLabel: $t('sec.more_in', { n: num(moreCount(total), $lang), tab: tabName(tab) }) });
  const count = (v, tone) => ({ main: num(v, $lang), tone: v ? tone : 'muted' });
  const codeClass = (c) => (/^[1-5]\d\d$/.test(c) ? `s${c[0]}` : '');
  const statusCell = (counts, verify = false) => {
    const list = statusList(counts, verify), code = list[0]?.[0] ?? '–';
    const warn = verify ? $t('sec.verify_2xx') : null;
    return { main: code, tone: codeClass(code), alert: warn, title: warn ?? code, ...more(list.length, 'statuses') };
  };
  const shortDay = (s) => dLabel(s.slice(0, 10), $lang).replace(/ \d{4}$/, '');   // two days: without the year, so it fits
  const colTime = $derived({ key: 'first', label: $t('col.time', { tz: TZ.label }), w: 11, sort: true, cell: (r) => {
    const c = timeCell(r.first, r.last, $lang), full = tRange(r.first, r.last, $lang);
    return { main: c.time, title: full, sub: c.dates ? `${shortDay(r.first)} – ${shortDay(r.last)}` : null };
  } });
  const colIp = (w, sort = true, key = 'ip') => ({ key, label: $t('sec.col.source_ip'), w, sort, cell: (r) => ipCell(r[key]) });
  const numCol = (key, label, w, tone) => ({ key, label, w, type: 'num', sort: true, cell: (r) => count(r[key], tone) });

  const colsUrls = $derived([
    { key: 'category', label: $t('col.category'), w: 17.5, sort: true, cell: (r) => ({ main: cat(r.category), tag: r.severity, sub: crs ? capecId(r.category) : null }) },
    { key: 'method_path', label: $t('col.endpoint'), w: 23.5, cell: (r) => {
      const up = upstreamList(r)[0];
      return { main: r.method_path, mono: true, open: true, wrap: true, sub: up === '-' ? $t('sec.host_rejected') : up, ...more(r.upstreams.length, 'upstreams'), tab: 'upstreams' };
    } },
    ...(crs ? [{ key: 'rules', label: $t('sec.col.rules'), w: 12, cell: (r) => ({ main: String(r.rules[0] ?? '–'), mono: true, title: data.rule_msgs?.[r.rules[0]], ...more(r.rules.length, 'rules') }) }] : []),
    numCol('hits', $t('col.hits'), 8),
    { key: 'status_counts', label: $t('col.status'), w: 10, cell: (r) => statusCell(r.status_counts, needsVerify(r)) },
    { key: 'top_ip', label: $t('sec.col.source_ip'), w: 18, cell: (r) => ipCell(r.top_ip, r.top_ip ? more(r.ip_count, 'sources') : {}) },
    colTime,
  ]);
  const colsIps = $derived([
    colIp(22),
    numCol('hits', $t('col.hits'), 9),
    { key: 'cats', label: $t('col.category'), w: 22, cell: (r) => {
      const list = catList(r.cats, sev), c = list[0]?.[0];
      return c ? { main: cat(c), tag: sev(c), ...more(list.length, 'categories') } : { main: '–' };
    } },
    { key: 'status_counts', label: $t('col.status'), w: 10, cell: (r) => statusCell(r.status_counts) },
    { key: 'ua', label: 'User-Agent', w: 26, cell: (r) => (r.ua ? { main: r.ua, open: true, wrap: true, tab: 'categories' } : { main: '–' }) },
    colTime,
  ]);
  const colsAccounts = $derived([
    { key: 'account', label: $t('sec.col.account'), w: 15.2, sort: true, cell: (r) => ({ main: r.account, tone: 'strong' }) },
    numCol('fail', $t('sec.col.fail'), 5.9, 'WARN'),
    numCol('lock', $t('sec.col.reset'), 6, 'ERROR'),
    numCol('ok', $t('sec.col.ok'), 6.5),
    ...['fail_ips', 'ok_ips'].map((key) => ({ key, label: $t(`sec.col.${key}`), w: 16.6, cell: (r) => ipCell(r[key][0], more(r[key].length, key)) })),
    { key: 'flags', label: $t('sec.col.flags'), w: 22.2, cell: (r) => {
      const f = flagKeys(r)[0];
      return f ? { main: $t(`flag.${f}`), tag: flagLevel(f), ...more(r.flags.length, 'flags') } : { main: '–' };
    } },
    colTime,
  ]);
  const colsLogins = $derived([
    colIp(22),
    numCol('fail', $t('sec.wrong_pw'), 13, 'WARN'),
    numCol('lock', $t('sec.col.reset'), 8, 'ERROR'),
    numCol('ok', $t('sec.col.login_ok'), 14),
    { key: 'accounts', label: $t('sec.col.accounts_tried'), w: 19, cell: (r) => ({ main: r.accounts[0] ?? '–', ...more(r.accounts.length, 'accounts') }) },
    { key: 'multi', label: $t('sec.col.flags'), w: 13, cell: (r) => (multiAccount(r) ? { main: $t('sec.multi_account'), tag: 1 } : { main: '–' }) },
    colTime,
  ]);
  const cols4xx = $derived([
    colIp(22),
    numCol('n', $t('sec.col.n4xx'), 13),
    { key: 'ua', label: 'User-Agent', w: 65, cell: (r) => ({ main: r.ua || '–', wrap: true }) },
  ]);

  // details dialog: tabs from securityRows.js, here with words
  const ipItem = (ip) => { const n = network(ip); return { a: ip.ip, ip: ip.ip, b: [n.own, n.text].filter(Boolean).join(' · ') }; };
  const ITEMS = {
    rules: (list) => list.map((id) => ({ a: String(id), b: data.rule_msgs?.[id], mono: true, copy: `${id} ${data.rule_msgs?.[id] || ''}`.trim() })),
    statuses: (list) => list.map(([c, n]) => ({ a: c, n, tone: codeClass(c), copy: `${c} ${n}` })),
    upstreams: (list, r) => list.map((up) => {
      const u = urlParts(r.method_path, up, hosts);
      const url = `${u.method} ${u.host ?? `[${up === '-' ? $t('sec.host_rejected') : $t('sec.host_unknown')}]`}${u.path}`.trim();
      return { a: up, b: url, copy: up === '-' ? url : `${up} ${url}` };
    }),
    sources: (list, r) => [...list.map(ipItem),
      ...(r.ip_count > 1 ? [{ a: $t('sec.dlg.more_ips', { n: num(r.ip_count - 1, $lang) }), b: $t('sec.dlg.search_raw'), note: true }] : [])],
    categories: (list) => list.map(([c, n]) => ({ a: cat(c), n, tag: sev(c), copy: `${cat(c)} ${n}` })),
    fail_ips: (list) => list.map(ipItem),
    ok_ips: (list) => list.map(ipItem),
    flags: (list) => list.map((f) => ({ a: $t(`flag.${f}`), tag: flagLevel(f) })),
    accounts: (list) => list.map((a) => ({ a })),
  };
  const tabsFor = (kind, r) => rowTabs(kind, r, { crs, sev }).map((x) => ({ id: x.id, label: tabName(x.id), count: x.count, items: ITEMS[x.id](x.items, r) }));
  const fact = (label, value, x = {}) => ({ label, value: value || '–', ...x });
  const detailsUrls = (r, tab) => ({
    title: r.method_path, sub: $t('sec.t.urls'), tab,
    facts: [fact($t('col.category'), crs ? `${cat(r.category)} (${capecId(r.category)})` : cat(r.category)),
      ...(needsVerify(r) ? [fact($t('col.status'), $t('sec.dlg.verify_2xx'), { warn: true })] : []),
      fact('User-Agent', r.ua), fact($t('sec.dlg.size'), r.sizes.length ? $t('sec.dlg.bytes', { n: r.sizes.map((n) => num(n, $lang)).join(' · ') }) : '')],
    tabs: tabsFor('urls', r),
  });
  const detailsIps = (r, tab) => ({
    title: r.ip.ip, sub: $t('sec.t.ips'), tab,
    facts: [fact($t('sec.dlg.network'), ipItem(r.ip).b), fact('User-Agent', r.ua)], tabs: tabsFor('ips', r),
  });
  const detailsAccounts = (r, tab) => ({
    title: r.account, sub: $t('sec.t.accounts'), tab,
    facts: [fact($t('sec.wrong_pw'), num(r.fail, $lang)), fact($t('sec.col.login_ok'), num(r.ok, $lang)),
      ...(r.notes.length ? [fact($t('sec.dlg.events'), r.notes.map(noteText).join('\n'))] : [])], tabs: tabsFor('accounts', r),
  });
  const detailsLogins = (r, tab) => ({ title: r.ip.ip, sub: $t('sec.t.logins'), tab, facts: [fact($t('sec.dlg.network'), ipItem(r.ip).b)], tabs: tabsFor('logins', r) });
  let blOpen = $state(false);   // blocklist dialog (2026-10-07)
</script>

{#if error && !data}
  <ErrorState {error} onretry={load} />
{:else if !data}
  <Skeleton kpis={8} charts={6} />
{:else}
  {@const k = data.kpi}
  {@const T = data.tables}
  <div class="content" class:dim={busy}>
    <div class="kpis four">
      <Kpi icon="shield" label={$t('sec.kpi.attack_requests')} value={k.attack_requests} tone="err" />
      <Kpi icon="globe" label={$t('sec.kpi.attack_ips')} value={k.attack_ips} tone="warn" />
      <Kpi icon="alert" label={$t(crs ? 'sec.kpi.critical_crs' : 'sec.kpi.critical')} value={k.critical_hits} tone="err" />
      <Kpi icon="pulse" label={$t('sec.kpi.urls_2xx')} value={k.attack_urls_2xx} tone="warn" />
      <Kpi icon="key" label={$t('sec.kpi.login_fail_ips')} value={k.login_fail_ips} tone="warn" />
      <Kpi icon="user" label={$t('sec.kpi.ok_after_fail')} value={k.accounts_ok_after_fail} tone="warn" />
      <Kpi icon="users" label={$t('sec.kpi.ok_other_ip')} value={k.accounts_ok_other_ip} tone="err" />
      <Kpi icon="refresh" label={$t('sec.kpi.resets')} value={k.resets} tone="err" />
    </div>

    <Findings items={findings} />

    <div class="grid">
      {#if data.by_category.length}
        <ChartCard title={$t('sec.by_category')} type="bar" labels={data.by_category.map((c) => cat(c[0]))}
          datasets={[{ label: $t('col.hits'), data: data.by_category.map((c) => c[1]), colors: data.by_category.map((c) => sevTok(c[2])) }]}
          options={{ indexAxis: 'y', plugins: { legend: { display: false } } }} />
        <ChartCard title={$t('sec.by_hour')} type="line" timeAxis labels={data.by_hour.map((h) => h[0])}
          datasets={[{ label: $t('col.hits'), data: data.by_hour.map((h) => h[1]), color: '--err' }]} />
      {/if}
      {#if data.top_ips.length}
        <ChartCard title={$t('sec.top_ips')} type="bar" labels={data.top_ips.map((r) => r.ip.ip)}
          datasets={[{ label: $t('col.hits'), data: data.top_ips.map((r) => r.hits), colors: data.top_ips.map((r) => (r.max_severity === 3 ? '--err' : r.max_severity === 2 ? '--warn' : '--muted')) }]}
          tooltipTitle={(i) => (data.top_ips[i].ip.org ? [data.top_ips[i].ip.ip, data.top_ips[i].ip.org] : data.top_ips[i].ip.ip)}
          options={{ indexAxis: 'y', plugins: { legend: { display: false } } }} />
        <HBar title={$t('sec.by_owner')} rows={data.by_owner.map(([o, n]) => ({ label: org(o), value: n }))} color="--violet" valueLabel={$t('col.hits')} />
      {/if}
      {#if k.login_fail_ips}
        <ChartCard title={$t('sec.login_by_hour')} type="line" timeAxis labels={data.login_by_hour.map((h) => h[0])}
          datasets={[{ label: $t('sec.wrong_pw'), data: data.login_by_hour.map((h) => h[1]), color: '--warn' }]} />
        <HBar title={$t('sec.login_top_ips')} rows={data.login_top_ips.map((r) => ({ label: r.ip, value: r.fail, org: r.org }))} color="--warn" valueLabel={$t('sec.wrong_pw')} />
      {/if}
      {#if !data.nginx}
        <Note>{$t('sec.no_nginx')}</Note>
      {/if}

      <DataTable compact {step} title={$t('sec.t.urls')} {folder} table="attack-urls" initial={T['attack-urls']} columns={colsUrls} details={detailsUrls} />

      {#if T['attack-ips'].total}
        <p class="dl wide-row"><a class="btn" href={withSource(`/api/v1/folders/${encodeURIComponent(folder)}/security/attack-ips.csv`)} download>{$t('sec.csv', { n: num(T['attack-ips'].total, $lang) })}</a>
          <button class="btn" onclick={() => (blOpen = true)}>{$t('bl.open')}</button>
          <span class="muted small">{$t('sec.csv_note')}</span></p>
        <BlocklistDialog {folder} bind:open={blOpen} />
      {/if}
      <DataTable compact {step} title={$t('sec.t.ips')} {folder} table="attack-ips" initial={T['attack-ips']} columns={colsIps} details={detailsIps} />

      {#if T.accounts.total}
        <DataTable compact {step} title={$t('sec.t.accounts')} {folder} table="accounts" initial={T.accounts} search={$route.q ? { text: $route.q, seq: $route.q, scroll: true } : null}
          columns={colsAccounts} details={detailsAccounts} />
      {/if}

      <DataTable compact {step} title={$t('sec.t.logins')} {folder} table="login-ips" initial={T['login-ips']} columns={colsLogins} details={detailsLogins} />

      <DataTable compact {step} title={$t('sec.t.ip4xx')} {folder} table="ip-4xx" initial={T['ip-4xx']} columns={cols4xx} />
    </div>
    <p class="muted foot">{crs ? $t('sec.footnote_crs', { version: data.crs.version, pl: data.crs.paranoia, n: data.crs.rules, th: data.crs.threshold }) : $t('sec.footnote')}</p>
  </div>
{/if}

<style>
  .content { transition: opacity 0.15s; }
  .content.dim { opacity: 0.6; }
  .foot { font-size: 0.75rem; margin-top: 18px; }
  .wide-row { grid-column: 1 / -1; margin: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; }
  .wide-row .small { font-size: 0.75rem; }
</style>
