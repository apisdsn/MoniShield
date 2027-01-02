<!-- Endpoints & SSL (docs/14-endpoints.md): addresses that are opened at a fixed interval, from this server and from collectors.
     Four filter tiles, a search, the table of endpoints and the details of the chosen one (24 hours of answer times, certificate,
     outages, settings). Admins add, edit, delete and check. GET /api/v1/endpoints and /{id}, again every 30 seconds while the
     page is visible. #e=<id> opens one. -->
<script>
  import { onMount, tick, untrack } from 'svelte';
  import { lang, t } from '../i18n.js';
  import { api } from '../api.js';
  import { route, build } from '../state.js';
  import { num } from '../format.js';
  import { TZ } from '../tz.js';
  import { errText } from '../srv.js';
  import { FILTERS, PILL, certCell, dateText, filterItems, fromText, goodDays, lastedText, placeColors, reasonText, responseText, startText, timeLabels, uptimeText, CERT_WARN } from '../endpoints.js';
  import Icon from '../lib/Icon.svelte';
  import MetricChart from '../lib/MetricChart.svelte';
  import EmptyState from '../lib/EmptyState.svelte';
  import ErrorState from '../lib/ErrorState.svelte';
  import SeverityTag from '../lib/SeverityTag.svelte';
  import EndpointForm from '../lib/EndpointForm.svelte';
  import { openConfig } from '../lib/ConfigDialogs.svelte';

  let { admin = false, reloadKey = 0, onready = null } = $props();
  const REFRESH_MS = 30000;

  let data = $state.raw(null), error = $state(null);
  let detail = $state.raw(null), detailError = $state(null);
  let sel = $state($route.e ? Number($route.e) : null);
  let filter = $state(null), query = $state('');
  let form = $state(null);             // {endpoint: null (new) | the detail to edit}
  let checked = $state(null), checking = $state(false), checkError = $state(null);
  let detailEl = $state();
  let seq = 0, dseq = 0;

  async function loadList() {
    const my = ++seq;
    try {
      const j = await api.get('/api/v1/endpoints');
      if (my === seq) { data = j; error = null; }
    } catch (e) { if (my === seq) error = e; }
    onready?.(true);
  }

  const items = $derived(data?.items || []);
  const shown = $derived(filterItems(items, filter, query));
  // the chosen one stays while it exists, also when a tile or the search hides its row
  const current = $derived(items.find((x) => x.id === sel) || shown[0] || items[0] || null);

  async function loadDetail() {
    const id = current?.id;
    const my = ++dseq;
    if (id === undefined) { detail = null; return; }
    try {
      const j = await api.get(`/api/v1/endpoints/${id}`);
      if (my === dseq) { detail = j; detailError = null; }
    } catch (e) { if (my === dseq) detailError = e; }
  }

  $effect(() => { void reloadKey; untrack(loadList); });
  $effect(() => { void [current?.id, reloadKey]; untrack(() => { checked = null; checkError = null; loadDetail(); }); });
  $effect(() => { const e = $route.e; if (e) untrack(() => { sel = Number(e); }); });
  onMount(() => {
    const refresh = () => { if (document.visibilityState === 'visible') { loadList(); loadDetail(); } };
    const id = setInterval(refresh, REFRESH_MS);
    document.addEventListener('visibilitychange', refresh);
    return () => { clearInterval(id); document.removeEventListener('visibilitychange', refresh); };
  });

  async function pick(id) {
    sel = id;
    if (!matchMedia('(max-width: 700px)').matches) return;   // on a phone the details are far below the table
    await tick();
    detailEl?.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  }

  const tiles = $derived(data ? FILTERS.map((k) => ({ k, n: data.counts[k === 'cert' ? 'certs' : k] })) : []);
  const TILE_TONE = { up: 'accent', slow: 'warn', down: 'err', cert: 'warn' };

  const colors = $derived(placeColors(items));
  const d = $derived(detail && current && detail.id === current.id ? detail : null);
  const labels = $derived(d ? timeLabels(d.times, TZ.minutes, $lang) : []);
  const ticks = $derived(d ? [0, 0.25, 0.5, 0.75].map((x) => Math.round(x * d.times.length)).concat(d.times.length - 1) : []);
  const datasets = $derived(d ? d.series.map((s) => ({ label: s.name, data: s.ms, color: colors[s.place] || '--muted' })) : []);
  const bySelf = $derived(!!d?.places.includes('monishield'));

  const cert = $derived.by(() => {
    if (!d) return [];
    if (!d.tls) return [{ l: $t('ep.cert.status'), v: $t('ep.cert.no_tls_cap') }];
    const c = d.certificate;
    if (!c) return [{ l: $t('ep.cert.status'), v: $t('ep.cert.not_seen_cap') }];
    const out = [];
    if (c.expires_at) out.push({ l: $t('ep.cert.until'), v: dateText(c.expires_at, TZ.minutes, $lang) });
    if (c.days !== null) out.push({ l: $t('ep.cert.left'), v: c.days <= 0 ? $t('ep.cert.expired') : num(c.days, $lang), tone: c.level });
    if (c.problem) out.push({ l: $t('ep.cert.status'), v: $t(`ep.reason_err.${c.problem}`), tone: 'err' });
    if (c.issuer) out.push({ l: $t('ep.cert.issuer_cap'), v: c.issuer });
    out.push({ l: $t('ep.cert.name'), v: $t(c.name_ok ? 'ep.yes' : 'ep.no'), tone: c.name_ok ? '' : 'err' });
    return out;
  });
  const settings = $derived(!d ? [] : [
    { l: $t('ep.set.interval'), v: d.interval_min === 1 ? $t('ep.set.minute_cap') : $t('ep.set.minutes_cap', { n: num(d.interval_min, $lang) }) },
    { l: $t('ep.f.expect'), v: d.expect_status },
    { l: $t('ep.set.alert'), v: d.alert_after === 1 ? $t('ep.set.check_cap') : $t('ep.set.checks_cap', { n: num(d.alert_after, $lang) }) },
  ]);

  async function checkNow() {
    const id = d.id;
    checking = true; checkError = null;
    try {
      await api.post(`/api/v1/endpoints/${id}/check`);
      await Promise.all([loadList(), loadDetail()]);
      if (current?.id === id) checked = id;
    } catch (e) { checkError = e; }
    checking = false;
  }
  async function saved(id) {
    form = null;
    if (id !== null) { sel = id; filter = null; query = ''; }
    else sel = null;
    await loadList();
    loadDetail();
  }
</script>

<div class="top">
  <p class="muted">{$t('ep.intro')}</p>
  {#if admin && items.length}<button type="button" class="btn primary tall" onclick={() => (form = { endpoint: null })}><Icon name="plus" size={16} />{$t('ep.add')}</button>{/if}
</div>

{#if error && !data}
  <ErrorState {error} onretry={loadList} />
{:else if !data}
  <div class="skel" aria-hidden="true"><div class="tiles">{#each Array(4) as _}<div class="card tile"></div>{/each}</div><div class="card blk"></div></div>
  <span class="sr-only" role="status">{$t('state.loading')}</span>
{:else if !items.length}
  <EmptyState title={$t('ep.empty.title')} text={$t(admin ? 'ep.empty.text' : 'ep.empty.text_user')}>
    {#if admin}<button type="button" class="btn primary tall" onclick={() => (form = { endpoint: null })}><Icon name="plus" size={16} />{$t('ep.add')}</button>{/if}
  </EmptyState>
{:else}
  <div class="page">
    {#if error}<ErrorState compact {error} onretry={loadList} />{/if}
    {#if admin && !data.alerts_on}
      <div class="card note"><p>{$t('ep.alerts_off_note')}</p><button type="button" class="btn tall" onclick={() => openConfig('notif')}>{$t('ep.open_notif')}</button></div>
    {/if}

    <div class="tiles">
      {#each tiles as x (x.k)}
        <button type="button" class="card tile" aria-pressed={filter === x.k} onclick={() => (filter = filter === x.k ? null : x.k)}>
          <i class="dot {TILE_TONE[x.k]}" aria-hidden="true"></i><b>{num(x.n, $lang)}</b>
          {#if x.k === 'cert'}<span class="wide">{$t('ep.tile.cert')}</span><span class="narrow">{$t('ep.tile.cert_short')}</span>{:else}<span>{$t(`ep.st.${x.k}`)}</span>{/if}
        </button>
      {/each}
    </div>

    <div class="find">
      <label><Icon name="search" size={16} /><input type="search" bind:value={query} placeholder={$t('ep.search_ph')} aria-label={$t('ep.search_ph')} /></label>
      <button type="button" class="btn tall" disabled={!filter && !query} onclick={() => { filter = null; query = ''; }}>{$t('ep.show_all')}</button>
    </div>

    <section class="card list" aria-label={$t('tab.endpoints')}>
      <table>
        <thead><tr>
          <th scope="col" class="c-name">{$t('ep.col.endpoint')}</th><th scope="col" class="c-from">{$t('ep.col.from_cap')}</th><th scope="col" class="c-state">{$t('ep.col.status')}</th>
          <th scope="col" class="c-ms num">{$t('ep.col.ms')}</th><th scope="col" class="c-bars">{$t('ep.col.days')}</th><th scope="col" class="c-up num">{$t('ep.col.uptime')}</th><th scope="col" class="c-cert">{$t('ep.col.cert')}</th>
        </tr></thead>
        <tbody>
          {#each shown as x (x.id)}
            {@const c = certCell(x, $t, $lang)}
            <!-- the button inside is the way in for the keyboard; the row click is a shortcut for the pointer -->
            <tr class:on={current?.id === x.id} onclick={() => pick(x.id)}>
              <th scope="row" class="c-name"><button type="button" aria-pressed={current?.id === x.id} onclick={(e) => { e.stopPropagation(); pick(x.id); }}><b>{x.name}</b><span class="mono muted" title={x.url}>{x.url}</span></button></th>
              <td class="c-from"><span title={x.place_names.join(', ')}>{fromText(x.place_names, $t)}</span></td>
              <td class="c-state"><SeverityTag level={PILL[x.status]} text={$t(`ep.st.${x.status}`)} /></td>
              <td class="c-ms num">{responseText(x, $t, $lang)}</td>
              <td class="c-bars"><span class="bars" role="img" aria-label={$t('ep.bars_label', { n: num(goodDays(x.bars), $lang) })}>{#each x.bars as b}<i class={b}></i>{/each}</span></td>
              <td class="c-up num">{uptimeText(x.uptime, $t, $lang)}</td>
              <td class="c-cert {c.tone}">{c.text}</td>
            </tr>
          {/each}
        </tbody>
      </table>
      {#if !shown.length}<p class="none muted">{$t('ep.none')}</p>{/if}
    </section>

    {#if current}
      <section class="card detail" aria-label={$t('ep.details_aria')} bind:this={detailEl}>
        {#if detailError}<ErrorState compact error={detailError} onretry={loadDetail} />{/if}
        {#if !d}
          <span class="muted" role="status">{$t('state.loading')}</span>
        {:else}
          <div class="head">
            <div class="who">
              <div class="line"><h2>{d.name}</h2><SeverityTag level={PILL[d.status]} text={$t(`ep.st.${d.status}`)} /></div>
              <span class="mono muted url">{d.url}</span>
            </div>
            {#if admin}
              <div class="acts">
                <button type="button" class="btn tall" disabled={!bySelf || checking} onclick={checkNow}><Icon name="refresh" size={16} />{$t(checked === d.id ? 'ep.checked' : 'ep.check_now')}</button>
                <button type="button" class="btn tall" onclick={() => (form = { endpoint: d })}>{$t('ep.edit')}</button>
              </div>
            {/if}
          </div>
          {#if admin && !bySelf && d.place_names.length}<p class="muted small">{$t('ep.by_collector_hint', { name: d.place_names.join(', ') })}</p>{/if}
          {#if checkError}<p class="small err" role="alert">{$errText(checkError)}</p>{/if}
          {#each d.old_config || [] as c (c.id)}
            <p class="small muted">{$t('ep.old_config_note', { name: c.name })} <a href={build({ tab: 'collectors', service: null, q: null })}>{$t('ep.open_collectors')}</a></p>
          {/each}

          <div class="cols">
            <MetricChart bare title={$t('ep.chart.title')} {labels} tips={labels} {datasets} bands={d.bands} ticksAt={ticks} fmt={(v) => `${num(v, $lang)} ms`}
              tickFmt={(v) => (v ? `${num(v, $lang)} ms` : '0')} max={200} summary={$t('ep.chart.label', { name: d.name })} />
            <div class="side">
              <h3>{$t('ep.cert.title')}</h3>
              <dl>{#each cert as r}<div><dt>{r.l}</dt><dd class={r.tone}>{r.v}</dd></div>{/each}</dl>
            </div>
          </div>
          <div class="cols">
            <div class="outs">
              <h3>{$t('ep.out.title')}</h3>
              {#if d.outages.length}
                <table>
                  <thead><tr><th scope="col">{$t('ep.out.started')}</th><th scope="col">{$t('ep.out.lasted')}</th><th scope="col">{$t('ep.out.reason')}</th></tr></thead>
                  <tbody>
                    {#each d.outages as o}
                      <tr><td>{startText(o.started, data.now, TZ.minutes, $t, $lang)}</td><td>{lastedText(o.seconds, $t, $lang)}</td><td>{reasonText(o.reason, o.code, d.expect_status, $t)}</td></tr>
                    {/each}
                  </tbody>
                </table>
              {:else}<p class="muted none0">{$t('ep.out.none_text')}</p>{/if}
            </div>
            <div class="side">
              <h3>{$t('ep.set.title')}</h3>
              <dl>{#each settings as r}<div><dt>{r.l}</dt><dd>{r.v}</dd></div>{/each}</dl>
            </div>
          </div>
        {/if}
      </section>
    {/if}
  </div>
{/if}

{#if form}
  <EndpointForm endpoint={form.endpoint} places={data?.places || []} onsaved={saved} onclose={() => (form = null)} />
{/if}

<style>
  .top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
  .top p { margin: 0; font-size: 0.875rem; min-width: 0; flex: 1 1 260px; }
  .tall { min-height: var(--touch); }
  .page, .skel { display: flex; flex-direction: column; gap: 14px; }
  .blk { height: 320px; }
  .note { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
  .note p { margin: 0; font-size: 0.875rem; flex: 1 1 260px; }

  .tiles { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
  .tile { display: flex; align-items: center; gap: 10px; min-height: 56px; padding: 8px 16px; text-align: left; color: var(--fg); font-size: 0.875rem; cursor: pointer; }
  .tile b { font-size: 1.25rem; font-weight: 600; }
  .tile .dot { width: 8px; height: 8px; margin: 0; }
  button.tile[aria-pressed='true'] { background: var(--seg-on); border-color: var(--accent); }
  .skel .tile { cursor: default; }
  .narrow { display: none; }

  .find { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 10px; }
  .find label { position: relative; display: block; }
  .find label :global(svg) { position: absolute; left: 14px; top: 50%; transform: translateY(-50%); color: var(--muted); pointer-events: none; }
  .find input { width: 100%; min-height: var(--touch); padding-left: 42px; }

  .list { padding: 0; overflow: hidden; container-type: inline-size; }
  table { width: 100%; border-collapse: collapse; table-layout: fixed; font-size: 0.875rem; }
  th, td { text-align: left; padding: 0 8px; border-bottom: 1px solid var(--row-line); font-weight: 400; vertical-align: middle; }
  thead th { height: 40px; font-size: 0.75rem; font-weight: 500; color: var(--muted); text-transform: none; }
  .list tbody tr { height: 60px; cursor: pointer; }
  .list tbody tr:last-child > * { border-bottom: 0; }
  .list tbody tr:hover { background: var(--nav-hover); }
  .list tbody tr.on { background: var(--seg-on); }
  .num { text-align: right; font-variant-numeric: tabular-nums; }
  .c-name { width: 27%; padding-left: 20px; }
  .c-from { width: 15%; }
  .c-state { width: 10%; }
  .c-ms { width: 11%; white-space: nowrap; }
  .c-bars { width: 17%; padding-left: 28px; }
  .c-up { width: 8%; }
  .c-cert { width: 12%; padding-left: 28px; padding-right: 20px; font-variant-numeric: tabular-nums; }
  td.c-from span { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .c-name button { display: block; width: 100%; min-height: var(--touch); padding: 0; border: 0; background: none; text-align: left; cursor: pointer; }
  .c-name b, .c-name span { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .c-name b { font-weight: 600; line-height: 1.25rem; text-transform: none; }
  .c-name span { line-height: 1.125rem; }
  td.muted, .muted { color: var(--muted); }
  .warn { color: var(--warn); font-weight: 600; }
  .err { color: var(--err); font-weight: 600; }
  .bars { display: flex; gap: 2px; height: 24px; }
  .bars i { flex: 1 1 0; border-radius: 2px; background: var(--accent); }
  .bars i.warn { background: var(--warn); }
  .bars i.err { background: var(--err); }
  .bars i.none { background: var(--line); }
  p.none { margin: 0; padding: 24px 20px; font-size: 0.875rem; }

  /* fewer columns when the card gets narrow: the details below still hold everything */
  @container (max-width: 900px) {
    .c-from { display: none; }
    .c-name { width: 27%; } .c-state { width: 13%; } .c-ms { width: 17%; } .c-bars { width: 19%; padding-left: 12px; } .c-up { width: 11%; } .c-cert { width: 13%; padding-left: 12px; padding-right: 12px; }
    .bars { gap: 1px; }
  }
  @container (max-width: 700px) {
    .c-bars { display: none; }
    .c-name { width: 40%; } .c-state { width: 14%; } .c-ms { width: 18%; } .c-up { width: 13%; } .c-cert { width: 15%; }
  }
  @container (max-width: 560px) {
    .c-ms, .c-up, .c-cert { display: none; }
    .c-name { width: 68%; } .c-state { width: 32%; }
  }

  .detail { display: flex; flex-direction: column; gap: 18px; container-type: inline-size; scroll-margin-top: 12px; }
  .head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
  .who { min-width: 0; display: flex; flex-direction: column; gap: 2px; }
  .line { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
  .line h2 { font-size: 1rem; text-transform: none; overflow-wrap: anywhere; }
  .url { overflow-wrap: anywhere; line-height: 1.125rem; }
  .acts { display: flex; flex-wrap: wrap; gap: 10px; }
  .small { margin: -8px 0 0; font-size: 0.8125rem; }
  .cols { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); gap: 20px 32px; }
  h3 { font-size: 0.875rem; line-height: 1.25rem; font-weight: 600; color: var(--heading); text-transform: none; }
  .side h3, .outs h3 { margin-bottom: 4px; }
  .side, .outs { min-width: 0; }
  dl { margin: 0; }
  dl div { display: flex; justify-content: space-between; align-items: center; gap: 16px; min-height: 40px; border-bottom: 1px solid var(--row-line); font-size: 0.875rem; }
  dt { color: var(--muted); flex: none; max-width: 60%; }
  dd { margin: 0; text-align: right; font-weight: 500; font-variant-numeric: tabular-nums; min-width: 0; overflow-wrap: anywhere; }
  .outs th, .outs td { height: 44px; padding: 6px 8px; font-variant-numeric: tabular-nums; overflow-wrap: break-word; }
  .outs thead th { height: 40px; }
  .outs tr > :first-child { width: 26%; padding-left: 0; }
  .outs tr > :nth-child(2) { width: 20%; }
  .outs tr > :last-child { padding-right: 0; }
  .none0 { margin: 0; padding: 12px 0; font-size: 0.875rem; }
  @container (max-width: 760px) { .cols { grid-template-columns: minmax(0, 1fr); } }

  @media (max-width: 1000px) { .wide { display: none; } .narrow { display: inline; } }
  @media (max-width: 700px) {
    .tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 420px) { .find { grid-template-columns: minmax(0, 1fr); } }
</style>
