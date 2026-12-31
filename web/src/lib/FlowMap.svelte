<!-- "Source IP → Destination IP Map" card + legend + flow table + notes (DRD §3.2, §7; inv. §2.2). Used by the Command Center and
     the service page (collapsed). `data` = the map part of GET /api/v1/folders/{folder}/command-center or /map[?module=…]. The
     flow table is the map's alternative (§7.9): the "Skip the map" link jumps there; "View in table" fills its filter.
     2D | 3D (Stage 64): remembered per browser; 3D by default on the Command Center, 2D elsewhere.
     The Command Center passes `side` (the country list beside the map, below it on a narrow screen), `below` (cards between
     the map and the flow table), its filtered `points`, the chosen `country` and the numbers of the legend (`outside`). -->
<script>
  import { tick } from 'svelte';
  import { lang, t, countryName } from '../i18n.js';
  import { load as loadPref, save as savePref } from '../store.js';
  import { num } from '../format.js';
  import { withSource } from '../api.js';
  import MapView from './MapView.svelte';
  import DataTable from './DataTable.svelte';
  import Note from './Note.svelte';
  import Flag from './Flag.svelte';

  let { data, folder, module = null, server = null, side = null, below = null, points = null, country = null, onselect = null,
        tone = 'accent', filtered = false, countsOnly = false, outside = null, stats = null } = $props();
  const main = $derived(!!side);   // the Command Center: the map fills the row of the country list
  let preset = $state(null), search = $state(null), seq = 0;
  const view = $derived(preset ?? (main ? 'world' : 'id'));
  let type = $state(loadPref('map_type', null));
  const mode = $derived(type === '2D' || type === '3D' ? type : main ? '3D' : '2D');
  const setMode = (m) => { type = m; savePref('map_type', m); };
  // without a page filter (service page) the map keeps its own chosen country
  let own = $state(null);
  const chosen = $derived(onselect ? country : own);
  const select = (cc) => (onselect ? onselect(cc) : (own = cc));
  const shown = $derived(points ?? (chosen ? data.points.map((p) => ({ ...p, dim: p.cc !== chosen })) : data.points));
  const abroad = $derived(outside?.abroad ?? data.abroad_requests), unlocated = $derived(outside?.unlocated ?? data.unlocated_requests);
  // realtime (Kafka or collector, the page's source): /api/v1/live/map sends event locations per second (no IPs). Only for the folder
  // currently being filled ("hello".folder); 204 = that source is not running -> EventSource stops, the map uses the normal animation.
  let liveOn = $state(false), mapRef = $state();
  $effect(() => {
    const f = folder, mod = module;
    if (typeof EventSource === 'undefined') return;
    const es = new EventSource(withSource('/api/v1/live/map'));
    es.addEventListener('hello', (e) => { try { liveOn = JSON.parse(e.data).folder === f; } catch { liveOn = false; } });
    es.onmessage = (e) => {
      if (!liveOn || filtered) return;
      try { for (const [lat, lon, n, m] of JSON.parse(e.data).p || []) if (!mod || m === mod) mapRef?.pulse({ lat, lon, n }); } catch { /* ignore */ }
    };
    es.addEventListener('end', () => { liveOn = false; es.close(); });
    es.onerror = () => { if (es.readyState === 2) liveOn = false; };
    return () => { es.close(); liveOn = false; };
  });
  const uid = `fm-${Math.random().toString(36).slice(2, 8)}`;

  const place = (l) => [l.city, l.region, $countryName(l.cc)].filter(Boolean).filter((x, i, a) => a.indexOf(x) === i).join(', ');
  const where = (r) => (r.location === 'internal' ? $t('map.internal') : r.location ? place(r.location) || $t('map.unknown') : $t('map.unknown'));
  const ccOf = (r) => (r.location && r.location !== 'internal' ? r.location.cc : null);
  async function pick(name) {
    search = { text: name, seq: ++seq };
    await tick();
    const el = document.getElementById(`${uid}-flows`);
    el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    el?.querySelector('input[data-filter]')?.focus({ preventScroll: true });
  }
</script>

<section class="card wide fm" aria-labelledby="{uid}-h">
  <header>
    <h2 id="{uid}-h">{$t('map.title')}{#if liveOn} <span class="live" title={$t('map.live_tip')}>{$t('map.live')}</span>{/if}</h2>
    <div class="segs">
      <div class="seg" role="group" aria-label={$t('map.type')}>
        {#each ['2D', '3D'] as m}<button type="button" aria-pressed={mode === m} onclick={() => setMode(m)}>{m}</button>{/each}
      </div>
      <div class="seg" role="group" aria-label={$t('map.preset')}>
        <button type="button" aria-pressed={view === 'id'} onclick={() => (preset = 'id')}>Indonesia</button>
        <button type="button" aria-pressed={view === 'world'} onclick={() => (preset = 'world')}>{$t('map.world')}</button>
      </div>
    </div>
  </header>
  <a class="skip" href="#{uid}-flows" onclick={(e) => { e.preventDefault(); const el = document.getElementById(`${uid}-flows`); el?.focus(); el?.scrollIntoView({ block: 'start' }); }}>{$t('map.skip')}</a>
  <div class="stage" class:main>
    <MapView points={shown} {server} tall={main} bind:preset={() => view, (v) => (preset = v)} {mode} country={chosen} onselect={select} {tone} {countsOnly}
      onpick={pick} label={$t('map.aria')} live={liveOn && !filtered} bind:this={mapRef} />
    {#if side}{@render side()}{/if}
  </div>
  <div class="legend" class:err={tone === 'err'}>
    <span><i class="dot loc"></i>{$t('map.lg.loc')}</span>
    <span><i class="dot srv"></i>{$t('map.lg.srv')}</span>
    <span><i class="dot cl"></i>{$t('map.lg.cluster')}</span>
    <span><i class="flow" aria-hidden="true"></i>{$t('map.lg.flow')}</span>
    <span class="muted">{$t(abroad === 1 ? 'map.lg.abroad_one' : 'map.lg.abroad_many', { n: num(abroad, $lang) })} · {$t(unlocated === 1 ? 'map.lg.unloc_one' : 'map.lg.unloc_many', { n: num(unlocated, $lang) })}</span>
  </div>
  {#if stats}<div class="stats">{@render stats()}</div>{/if}
</section>
{#if below}<div class="wide-slot below">{@render below()}</div>{/if}
<div id="{uid}-flows" class="wide-slot" tabindex="-1">
  <DataTable title={$t('map.flows')} {folder} table="flows" params={module ? { module } : {}} initial={data.tables.flows} {search} columns={[
    { key: 'src', label: $t('map.col.src'), type: 'ip', sort: true },
    { key: 'location', label: $t('map.col.location'), fmt: (r) => where(r), custom: true, minw: 180 },
    { key: 'module', label: $t('map.col.module'), cls: () => 'nowrap sys', sort: true },
    { key: 'pods', label: $t('map.col.pods'), custom: true, minw: 170 },
    { key: 'requests', label: $t('col.requests'), type: 'num', sort: true },
  ]}>
    {#snippet cell(r, c)}
      {#if c.key === 'location'}<span class="place"><Flag cc={ccOf(r)} /><span>{where(r)}</span></span>
      {:else}<div class="small">{#each r.pods as [p, n]}<div class="nowrap"><code>{p}</code> ×{num(n, $lang)}</div>{/each}</div>{/if}
    {/snippet}
  </DataTable>
</div>
<Note>{$t('map.note', { server: server?.ip ?? '' })}</Note>

<style>
  .fm header { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 12px; }
  .segs { display: flex; flex-wrap: wrap; gap: 10px; }
  .seg { gap: 2px; min-height: 44px; box-sizing: border-box; background: transparent; }
  .seg button { min-height: 36px; padding: 0 14px; font-size: 0.8125rem; display: inline-flex; align-items: center; justify-content: center; }
  .stage { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; }
  .skip { position: absolute; left: -9999px; }
  .skip:focus { position: static; display: inline-block; margin-bottom: 8px; }
  .live { display: inline-flex; align-items: center; gap: 6px; margin-left: 8px; padding: 2px 9px; border-radius: 999px; font-size: 0.75rem; font-weight: 700; color: var(--err); border: 1px solid color-mix(in srgb, var(--err) 50%, transparent); vertical-align: middle; }
  .live::before { content: ''; width: 7px; height: 7px; border-radius: 50%; background: var(--err); }
  .legend { display: flex; flex-wrap: wrap; gap: 6px 18px; align-items: center; margin-top: 10px; font-size: 0.8125rem; }
  .legend span { display: inline-flex; align-items: center; gap: 6px; }
  .dot { width: 12px; height: 12px; border-radius: 50%; display: inline-block; }
  .dot.loc { background: var(--accent); box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 45%, transparent); }
  .dot.srv { background: var(--c10); }
  .dot.cl { width: 16px; height: 16px; background: color-mix(in srgb, var(--accent) 28%, transparent); box-shadow: inset 0 0 0 2px var(--accent); }
  .flow { width: 26px; height: 3px; border-radius: 2px; display: inline-block; position: relative;
    background: linear-gradient(90deg, color-mix(in srgb, var(--accent) 20%, transparent), var(--accent)); }
  .legend.err .dot.loc { background: var(--err); box-shadow: 0 0 0 2px color-mix(in srgb, var(--err) 45%, transparent); }
  .legend.err .dot.cl { background: color-mix(in srgb, var(--err) 28%, transparent); box-shadow: inset 0 0 0 2px var(--err); }
  .legend.err .flow { background: linear-gradient(90deg, color-mix(in srgb, var(--err) 20%, transparent), var(--err)); }
  .flow::after { content: ''; position: absolute; right: -2px; top: -2.5px; width: 8px; height: 8px; border-radius: 50%; background: var(--c10); }
  .wide-slot { grid-column: 1 / -1; min-width: 0; }
  .small { font-size: 0.75rem; }
  .stats { margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--row-line); }
  .place { display: inline-flex; align-items: center; gap: 8px; }
  .below { display: flex; flex-direction: column; gap: 18px; }
  .below > :global(*) { margin: 0; }
  @container (min-width: 900px) { .stage.main { grid-template-columns: minmax(0, 1fr) 300px; gap: 24px; } }
  .fm { container-type: inline-size; }
  @media (max-width: 900px), (pointer: coarse) { .seg button { min-height: var(--touch); } .seg { padding: 0 3px; align-items: center; } }
</style>
