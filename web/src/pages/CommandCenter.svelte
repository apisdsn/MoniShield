<!-- Command Center (Stage 22, DRD §12, TRD §12): absorbs the IP Map tab (ASSUMPTION DRD §12) at the same address (#/peta, ?modul=).
     One request: GET /api/v1/folders/{folder}/command-center[?module=…] = main KPIs (+ previous folder) + "what needs attention"
     + hourly + map data (IP Map response). Layout: 6 operational KPIs with ▲/▼ change vs the previous folder ·
     module picker + map numbers · map as wide and tall as the screen (main content, owner request) · attention card ·
     2 hourly charts (requests; 5xx & attacks — different scales, so two charts, not two axes) · flow table.
     Source = log folders (Kafka deferred, Stage 23); refreshed on ingest or "Muat ulang". Changing the module only filters the
     map; map position and zoom are kept. Stage 24 item 9: "Unduh ringkasan (PDF)" = browser print of one landscape A4 page
     (KPIs, map, attention items) in the light theme; no PDF library on the server.
     Stage 64: one filter (layer, country; in the address) drives the map, the country list, the Path of a Request and the
     lists of source IPs and latest findings. The numbers come from the server's exact cells (pathFlow.js), so changing the
     filter only fetches the lists (/request-path). -->
<script>
  import { tick, untrack } from 'svelte';
  import { get } from 'svelte/store';
  import { lang, t, countryName } from '../i18n.js';
  import { api } from '../api.js';
  import { theme } from '../theme.js';
  import { num, delta, fLabel, sysName } from '../format.js';
  import { APP_NAME } from '../brand.js';
  import { load as loadPref, save as savePref } from '../store.js';
  import { route, go, build } from '../state.js';
  import { NGINX } from '../site.js';
  import Kpi from '../lib/Kpi.svelte';
  import Alert from '../lib/Alert.svelte';
  import ChartCard from '../lib/ChartCard.svelte';
  import FlowMap from '../lib/FlowMap.svelte';
  import CountryList from '../lib/CountryList.svelte';
  import PathFlow from '../lib/PathFlow.svelte';
  import FilterLists from '../lib/FilterLists.svelte';
  import { LAYERS, OTHER, countryRows, matches, total } from '../pathFlow.js';
  import Note from '../lib/Note.svelte';
  import Skeleton from '../lib/Skeleton.svelte';
  import ErrorState from '../lib/ErrorState.svelte';
  import Icon from '../lib/Icon.svelte';

  let { folder, server = null, reloadKey = 0, onready = null } = $props();
  const STATS = [['source_ips', 'ips'], ['locations', 'locations'], ['countries', 'countries'], ['modules', 'modules'], ['dest_pods', 'pods'], ['requests', 'requests']];
  let data = $state.raw(null), busy = $state(false), error = $state(null), printing = $state(false), printedAt = $state(''), snap = $state('');
  let seq = 0;
  const module = $derived($route.module || null);
  async function load() {
    const my = ++seq;
    busy = true; error = null; onready?.(false);
    try {
      const q = module ? `?module=${encodeURIComponent(module)}` : '';
      const j = await api.get(`/api/v1/folders/${encodeURIComponent(folder)}/command-center${q}`);
      if (my === seq) data = j;
    } catch (e) {
      if (my === seq) {
        if (e.status === 404 && module) go({ module: null }, { replace: true });   // module not in this folder -> all modules
        else error = e;
      }
    } finally {
      if (my === seq) { busy = false; onready?.(true); }
    }
  }
  $effect(() => { void [folder, module, reloadKey]; if (folder) untrack(load); });

  // the map filter (Stage 64)
  const layer = $derived($route.layer || null), country = $derived($route.country || null);
  const setFilter = (patch) => go(patch, { replace: true });
  const cells = $derived(data?.path?.cells || []);
  const rows = $derived(countryRows(cells, { layer, chosen: country }));
  const tone = $derived(layer && layer !== 'ok' ? 'err' : 'accent');
  const shownN = $derived(total(cells, { layer, country, listed: rows.listed }));
  const what = $derived([layer ? $t(`path.layer.${layer}`) : null, country ? (country === OTHER ? $t('map.other') : $countryName(country)) : null]
    .filter(Boolean).join(' · ') || $t('cc.all_shown'));
  // the sentence "Showing {n} requests: {what}" with its two values in bold
  const sentence = $derived($t(shownN === 1 ? 'cc.showing_one' : 'cc.showing_many', { n: '\u0001', what: '\u0002' }).split(/(\u0001|\u0002)/));
  // the map's points under the filter: the requests of the layer; places outside the chosen country are dimmed
  const points = $derived((data?.map?.points || [])
    .map((p) => ({ ...p, requests: layer ? p.layers?.[layer] || 0 : p.requests, dim: !!country && !matches(p.cc || null, country, rows.listed) }))
    .filter((p) => p.requests > 0)
    .sort((a, b) => a.requests - b.requests));
  const outside = $derived(layer || country ? {
    abroad: cells.reduce((a, c) => a + ((!layer || c[1] === layer) && c[0] !== null && c[0] !== 'ID' && matches(c[0], country, rows.listed) ? c[3] : 0), 0),
    unlocated: country ? 0 : cells.reduce((a, c) => a + (c[1] === layer && c[0] === null ? c[3] : 0), 0),
  } : null);

  let lists = $state.raw(null), listsFailed = $state(false), listSeq = 0;
  async function loadLists(f, m, l, c) {
    const my = ++listSeq;
    listsFailed = false;
    const q = new URLSearchParams();
    for (const [k, v] of [['module', m], ['layer', l], ['country', c === OTHER ? null : c]]) if (v) q.set(k, v);
    try {
      const j = await api.get(`/api/v1/folders/${encodeURIComponent(f)}/request-path${q.size ? `?${q}` : ''}`);
      if (my === listSeq) lists = j;
    } catch { if (my === listSeq) { lists = null; listsFailed = true; } }
  }
  $effect(() => { const a = [folder, module, layer, country, reloadKey]; if (a[0]) untrack(() => loadLists(a[0], a[1], a[2], a[3])); });
  // the HTTP cards read the ingress, else the busiest access log of the folder: the card label names the service when it is not the ingress
  const httpSvc = $derived(data?.http_service || null);
  const httpCaption = $derived(httpSvc && httpSvc !== NGINX ? $t('cc.from_svc_sub', { svc: sysName(httpSvc) }) : null);

  // change vs the previous folder; ingress-based KPIs are compared only when yesterday's ingress log is comparable (Overview rule)
  const NGX = new Set(['requests', 'n5xx', 'upstream_errors', 'attack_ips']);
  // comparison (owner request 2026-10-07): average of comparable folders (default) or the previous folder; per browser
  let cmp = $state(loadPref('cc_cmp', 'avg') === 'prev' ? 'prev' : 'avg');
  const setCmp = (v) => { cmp = v; savePref('cc_cmp', v); };
  const d = (key, good = false) => {
    const v = data?.kpi[key], b = data?.baseline;
    if (v === null || v === undefined) return null;
    const avgN = b ? (NGX.has(key) ? b.n_nginx : b.n_all) : 0;
    if (cmp === 'avg' && b && b.kpi[key] !== null && b.kpi[key] !== undefined)
      return delta(v, b.kpi[key], null, $lang, { good, label: $t('cc.cmp.avg_label', { n: avgN, v: num(b.kpi[key], $lang) }) });
    const p = data?.prev;
    if (!p || p.kpi[key] === null) return null;
    return delta(v, p.kpi[key], p.folder, $lang, { good, comparable: p.comparable[NGX.has(key) ? 'nginx' : 'all'] });
  };
  const avgMissing = $derived(cmp === 'avg' && data?.baseline && data.baseline.n_all < 3);

  // attention items: key + numbers from the server, sentences from the dictionary, links to their source page
  const items = $derived((data?.attention || []).map((a) => {
    const p = { n: num(a.n, $lang), ips: num(a.ips ?? 0, $lang), resets: num(a.resets ?? 0, $lang), kind: a.kind ?? '', upstream: a.upstream ?? '',
                top: num(a.top ?? 0, $lang), total: num(a.total ?? 0, $lang), templates: num(a.templates ?? 0, $lang), prev: num(a.prev ?? 0, $lang),
                date: a.prev_folder ? fLabel(a.prev_folder, $lang) : '', service: sysName(a.service ?? '') };
    if (a.basis === 'avg') p.days = num(a.days ?? 0, $lang);
    const text = a.key === 'n5xx' && !a.upstream ? $t('cc.a.n5xx.text_plain') : a.key === 'login' && !a.resets ? $t('cc.a.login.text_none')
      : a.basis === 'avg' ? $t(`cc.a.${a.key}.text_avg`, p) : $t(`cc.a.${a.key}.text`, p);
    const svc = a.tab === 'service';
    return { title: $t(`cc.a.${a.key}.title`, p), text, tone: a.tone, link: $t('cc.open', { page: svc ? p.service : $t(`tab.${a.tab}`) }),
             href: build({ tab: a.tab, service: svc ? a.service : null, folder, module: null }) };
  }));
  const hours = $derived(data?.by_hour?.hours || []);

  async function printSummary() {
    const prev = get(theme);
    printing = true;
    printedAt = new Intl.DateTimeFormat($lang === 'en' ? 'en-GB' : 'id-ID', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Jakarta' }).format(new Date());
    if (prev !== 'light') theme.set('light');   // paper: light theme; map & charts redraw with light tokens
    await tick();
    await new Promise((r) => setTimeout(r, 1200));   // give the map time to finish redrawing
    // the map is printed as an image: a screen-sized WebGL canvas does not adapt to the paper width
    try { snap = document.querySelector('main .mapwrap.tall')?.__snapshot?.() || ''; } catch { snap = ''; }
    await tick();
    // restore the view after the print dialog closes (afterprint; Firefox does not block in print()); 2-minute fallback
    let done = false;
    const restore = () => { if (done) return; done = true; snap = ''; if (prev !== 'light') theme.set(prev); printing = false; };
    window.addEventListener('afterprint', restore, { once: true });
    setTimeout(restore, 120000);
    window.print();
  }
</script>

{#if error && !data}
  <ErrorState {error} onretry={load} />
{:else if !data}
  <Skeleton kpis={6} charts={1} />
{:else}
  {@const k = data.kpi}
  {@const m = data.map}
  <div class="content" class:dim={busy} class:printing>
    <div class="print-only phead">
      <b>{APP_NAME} — {$t('cc.print.title')}</b>
      <span>{$t('cc.print.sub', { date: fLabel(folder, $lang), at: printedAt })}</span>
    </div>
    <div class="ccbar no-print">
      <button class="btn" onclick={printSummary} disabled={printing}><Icon name="file" size={16} /> {$t('cc.print.button')}</button>
      <span class="muted small">{$t('cc.print.hint')}</span>
      <span class="cmp">
        <span class="muted small" id="cmp-l">{$t('cc.cmp.label')}</span>
        <span class="seg" role="radiogroup" aria-labelledby="cmp-l">
          <button role="radio" aria-checked={cmp === 'avg'} onclick={() => setCmp('avg')}>{$t('cc.cmp.avg', { n: data?.baseline?.window ?? 7 })}</button>
          <button role="radio" aria-checked={cmp === 'prev'} onclick={() => setCmp('prev')}>{$t('cc.cmp.prev')}</button>
        </span>
      </span>
    </div>
    {#if avgMissing}<p class="muted small cmpnote no-print">{$t('cc.cmp.not_enough', { n: data.baseline.n_all })}</p>{/if}
    <div class="kpis cc">
      <Kpi icon="pulse" label={$t('cc.kpi.requests')} caption={httpCaption} value={k.requests} missing={$t('cc.no_nginx')} delta={d('requests', true)} />
      <Kpi icon="alert" label={$t('cc.kpi.n5xx')} caption={httpCaption} value={k.n5xx} tone={k.n5xx ? 'err' : null} missing={$t('cc.no_nginx')} delta={d('n5xx')} />
      <Kpi icon="alert" label={$t('cc.kpi.errors')} value={k.errors} tone={k.errors ? 'err' : null} delta={d('errors')} />
      <Kpi icon="server" label={$t('cc.kpi.upstream')} full={$t('cc.kpi.upstream_full')} value={k.upstream_errors} tone={k.upstream_errors ? 'err' : null} delta={d('upstream_errors')} />
      <Kpi icon="shield" label={$t('cc.kpi.attack_ips')} value={k.attack_ips} tone={k.attack_ips ? 'warn' : null} delta={d('attack_ips')} />
      <Kpi icon="key" label={$t('cc.kpi.login_ips')} value={k.login_fail_ips} tone={k.login_fail_ips ? 'warn' : null} delta={d('login_fail_ips')} />
    </div>

    {#snippet attention()}
      {#if snap}<figure class="snap"><img src={snap} alt={$t('map.title')} /><figcaption>{$t('map.title')} · {$t(m.abroad_requests === 1 ? 'map.lg.abroad_one' : 'map.lg.abroad_many', { n: num(m.abroad_requests, $lang) })} · {$t(m.unlocated_requests === 1 ? 'map.lg.unloc_one' : 'map.lg.unloc_many', { n: num(m.unlocated_requests, $lang) })} · {$t('map.attr_pre')} MaxMind · GeoNames · Natural Earth</figcaption><dl class="mapstats">{#each STATS as [key, lbl]}<div><dt>{$t(`map.kpi.${lbl}`)}</dt><dd>{num(m.kpi[key], $lang)}</dd></div>{/each}</dl></figure>{/if}
      {#if items.length}
        <Alert title={$t('cc.attention')} {items} />
      {:else}
        <section class="card calm" aria-label={$t('cc.attention')}><h2>{$t('cc.attention')}</h2><p class="muted">{$t('cc.none')}</p></section>
      {/if}
      {#if hours.length}
        <div class="grid hourly no-print">
          <ChartCard title={httpSvc === NGINX ? $t('cc.hour.requests') : $t('cc.hour.requests_svc', { svc: sysName(httpSvc) })} type="bar" timeAxis labels={hours} chip={$t('chip.hourly')}
            datasets={[{ label: $t('cc.kpi.requests'), data: data.by_hour.requests, color: '--accent' }]} options={{ plugins: { legend: { display: false } } }} />
          <ChartCard title={$t('cc.hour.problems')} type="line" timeAxis labels={hours} chip={$t('chip.hourly')}
            datasets={[{ label: $t('cc.kpi.n5xx'), data: data.by_hour.n5xx, color: '--err' }, { label: $t('cc.hour.attacks'), data: data.by_hour.attacks, color: '--warn' }]} />
        </div>
      {/if}
    {/snippet}

    {#if m.available}
      {#snippet stats()}
        <dl class="mapstats" aria-label={$t('cc.map_stats')}>
          {#each STATS as [key, lbl]}
            <div><dt>{$t(`map.kpi.${lbl}`)}</dt><dd>{num(m.kpi[key], $lang)}</dd></div>
          {/each}
        </dl>
      {/snippet}
      {#snippet side()}<CountryList data={rows} chosen={country} {tone} onselect={(c) => setFilter({ country: c })} />{/snippet}
      {#snippet below()}
        <div class="pathrow no-print">
          <div class="pathgrid">
            <PathFlow {cells} {layer} chosen={country} listed={rows.listed} scheme={data.scheme} onfilter={setFilter} />
            <FilterLists data={lists} failed={listsFailed} {layer} other={country === OTHER} />
          </div>
        </div>
        {@render attention()}
      {/snippet}
      <div class="modsel">
        <label for="map-mod" class="sr-only">{$t('map.module')}</label>
        <select id="map-mod" class="no-print" value={module ?? ''} onchange={(e) => go({ module: e.currentTarget.value || null })}>
          <option value="">{$t('map.all_modules')}</option>
          {#each m.modules as x}<option value={x}>{x}</option>{/each}
        </select>
        <p class="showing no-print" aria-live="polite">{#each sentence as part}{#if part === '\u0001'}<b class="num shown">{num(shownN, $lang)}</b>{:else if part === '\u0002'}<b>{what}</b>{:else}{part}{/if}{/each}</p>
        {#if layer || country}<button type="button" class="btn clear no-print" onclick={() => setFilter({ layer: null, country: null })}><Icon name="close" size={16} />{$t('cc.clear_filter')}</button>{/if}
      </div>
      <div class="grid">
        <FlowMap data={m} {folder} module={m.module} {server} {side} {below} {stats} {points} {country} {tone} {outside} filtered={!!(layer || country)} countsOnly={!!layer}
          onselect={(c) => setFilter({ country: c })} />
      </div>
    {:else}
      <div class="grid">{@render attention()}</div>
      <Note>{$t('map.no_nginx')}</Note>
    {/if}
  </div>
{/if}

<style>
  .content { transition: opacity 0.15s; }
  .content.dim { opacity: 0.6; }
  .cmp { margin-left: auto; display: inline-flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .cmpnote { margin: -6px 0 10px; text-align: right; }
  .ccbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 6px 12px; margin: -4px 0 12px; }
  .ccbar .btn { display: inline-flex; align-items: center; gap: 6px; }
  .small { font-size: 0.75rem; }
  .modsel { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 22px; margin-bottom: 14px; }
  .modsel select { min-width: 220px; max-width: 100%; height: 44px; }
  .showing { margin: 0; color: var(--muted); line-height: 20px; }
  .showing b { color: var(--fg); font-weight: 600; }
  .clear { height: 44px; }
  .mapstats { display: flex; flex-wrap: wrap; gap: 6px 18px; margin: 0; font-size: 0.8125rem; }
  .mapstats div { display: flex; gap: 6px; align-items: baseline; }
  .mapstats dt { color: var(--muted); }
  .mapstats dd { margin: 0; color: var(--fg); font-weight: 600; font-variant-numeric: tabular-nums; }
  .calm h2 { font-size: 0.9375rem; font-weight: 600; color: var(--heading); margin: 0 0 8px; }
  .calm p { margin: 0; font-size: 0.8125rem; }
  .hourly { margin-top: 0; }
  .pathrow { container-type: inline-size; }
  .pathgrid { display: grid; grid-template-columns: minmax(0, 1fr); gap: 18px; align-items: stretch; }
  @container (min-width: 900px) { .pathgrid { grid-template-columns: minmax(0, 1fr) 400px; } }
  .print-only { display: none; }
  .printing :global(.mapwrap.tall) { height: 300px; min-height: 0; }   /* while preparing to print: the map is redrawn shorter */
  .snap { display: none; }
  @media (min-width: 1200px) { .kpis.cc { grid-template-columns: repeat(6, minmax(0, 1fr)); } }

  /* PDF summary (browser print): one landscape A4 page with header, KPIs, map numbers, map, attention items */
  @media print {
    @page { size: A4 landscape; margin: 8mm; }
    :global(html), :global(body) { background: #fff !important; }
    :global(.side), :global(.backdrop), :global(.skip), :global(header.top), :global(.band), :global(.toast) { display: none !important; }
    :global(.wrap) { margin: 0 !important; padding: 0 !important; border: 0 !important; background: none !important; }
    :global(.wrap .ttl) { padding: 0 0 6px !important; margin: 0 !important; }
    :global(.wrap .body) { padding: 0 !important; }
    :global(html), :global(body), :global(#app), :global(.wrap), :global(main) { min-height: 0 !important; height: auto !important; }
    .content :global(.wide-slot:has(.dt)) { display: none !important; }   /* flow table below the map */
    .content { zoom: 0.7; }
    .content :global(.fm) { display: none !important; }   /* the interactive map is replaced by its image (.snap) */
    .content :global(.below) { gap: 8px !important; }
    .snap { display: block; margin: 0; }
    .snap img { width: 100%; height: auto; max-height: 300px; object-fit: contain; display: block; border-radius: 10px; border: 1px solid #d5dbe1; }
    .snap figcaption { font-size: 0.75rem; color: #555; margin-top: 4px; }
    .print-only { display: flex; justify-content: space-between; gap: 12px; margin: 0 0 8px; font-size: 0.9rem; }
    .no-print, .content :global(.dt), .content :global(.note), .content :global(.skip), .content :global(.mb) { display: none !important; }
    .content :global(.card), .content :global(.kpi) { box-shadow: none !important; break-inside: avoid; }
    .content :global(.alert) { break-inside: auto !important; margin: 0; }
    .content :global(.alert ol) { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; }
    .content :global(.alert li) { padding: 6px 10px; break-inside: avoid; }
    .content :global(.alert a) { display: none; }
    .kpis.cc { grid-template-columns: repeat(6, minmax(0, 1fr)); margin-bottom: 8px; }
    * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  }
</style>
