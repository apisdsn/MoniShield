<!-- Source IPs and Latest Findings of the map filter (Stage 64), from GET /api/v1/folders/{folder}/request-path. The busiest
     addresses of the filter and its newest requests that need a look; every address links to its IP profile (IpCell).
     `data` = null while loading; `failed` when the request did not succeed. -->
<script>
  import { lang, t, countryName } from '../i18n.js';
  import { num } from '../format.js';
  import { FINDINGS } from '../pathFlow.js';
  import Flag from './Flag.svelte';
  import IpCell from './IpCell.svelte';

  let { data = null, failed = false, layer = null, other = false } = $props();   // other: "Other Countries" is chosen; the lists cover all
  const ROWS = 8;   // findings the server sends at most; only a full card stretches to the height of the column beside it
  const finding = $derived(layer && FINDINGS.includes(layer));
  const label = (l, all) => [l ? $t(`path.layer.${l}`) : $t(all), other ? $t('cc.all_countries') : null].filter(Boolean).join(' · ');
  const country = (cc) => (cc ? $countryName(cc) : $t('map.unlocated'));
  const clock = (ts) => ($lang === 'en' ? ts.slice(11) : ts.slice(11).replaceAll(':', '.'));
  const tone = (l) => (l === 'attack' || l === 'error' ? 'err' : 'warn');
</script>

<div class="lists">
  <section class="card ips" aria-labelledby="fl-ips">
    <header><h2 id="fl-ips">{$t('cc.ips')}</h2><span class="muted sub">{label(layer, 'cc.all_requests')}</span></header>
    {#if failed}<p class="empty" role="alert">{$t('cc.lists_failed')}</p>
    {:else if data && !data.ips.length}<p class="empty">{$t('cc.no_ips')}</p>
    {:else}
      <ul>
        {#each data?.ips || [] as p (p.ip.ip)}
          <li><Flag cc={p.country} size={24} name={country(p.country)} /><div class="cell"><IpCell ip={p.ip} /></div><b>{num(p.n, $lang)}</b></li>
        {/each}
      </ul>
    {/if}
  </section>
  <section class="card found" class:full={data?.findings.length === ROWS} aria-labelledby="fl-found">
    <header><h2 id="fl-found">{$t('cc.findings')}</h2><span class="muted sub">{label(finding ? layer : null, 'cc.all_layers')}</span></header>
    {#if failed}<p class="empty" role="alert">{$t('cc.lists_failed')}</p>
    {:else if data && !data.findings.length}<p class="empty">{$t('cc.no_findings')}</p>
    {:else}
      <ul>
        {#each data?.findings || [] as f, i (i)}
          <li>
            <span class="req" title="{f.method || ''} {f.path}">{f.method || ''} {f.path}</span>
            <span class="pill {tone(f.layer)}">{$t(`path.layer.${f.layer}`)}</span>
            <span class="who"><Flag cc={f.country} name={country(f.country)} /><IpCell ip={f.ip} /></span>
            <span class="at" title={f.ts}>{clock(f.ts)} · {f.status ?? '–'}</span>
          </li>
        {/each}
      </ul>
    {/if}
  </section>
</div>

<style>
  .lists { display: flex; flex-direction: column; gap: 18px; min-width: 0; }
  section { display: flex; flex-direction: column; padding-bottom: 10px; margin: 0; min-width: 0; }
  .found.full { flex: 1 1 auto; }
  header { display: flex; justify-content: space-between; align-items: baseline; gap: 4px 12px; flex-wrap: wrap; margin: 0; padding-bottom: 8px; }
  h2 { font-size: 0.9375rem; font-weight: 600; color: var(--heading); }
  .sub { font-size: 0.8125rem; }
  ul { list-style: none; margin: 0; padding: 0; }
  li { border-top: 1px solid var(--row-line); }
  .empty { margin: 0; padding: 16px 0; border-top: 1px solid var(--row-line); color: var(--muted); }
  .ips li { display: grid; grid-template-columns: 24px minmax(0, 1fr) auto; gap: 12px; align-items: center; min-height: 54px; padding: 4px 0; }
  .ips b { font-weight: 600; font-variant-numeric: tabular-nums; text-align: right; }
  .cell { min-width: 0; }
  .cell :global(.ipc), .who :global(.ipc) { min-width: 0; }
  .cell :global(.own) { -webkit-line-clamp: 1; line-clamp: 1; line-height: 16px; }
  .cell :global(.own.open) { -webkit-line-clamp: unset; line-clamp: unset; }
  .found li { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 4px 12px; align-items: center; padding: 10px 0; }
  .req { font-family: var(--mono); font-size: 0.8125rem; line-height: 19px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .pill { justify-self: end; display: inline-flex; align-items: center; height: 22px; padding: 0 8px; border-radius: 6px; font-size: 0.75rem; font-weight: 600; white-space: nowrap; }
  .pill.err { color: var(--err); background: color-mix(in srgb, var(--err) 10%, transparent); }
  .pill.warn { color: var(--warn); background: color-mix(in srgb, var(--warn) 12%, transparent); }
  .who { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .who :global(.ipc b) { font-weight: 400; color: var(--muted); }
  .who :global(.own.static) { display: none; }
  .at { font-size: 0.75rem; color: var(--muted); text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
</style>
