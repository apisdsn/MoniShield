<!-- Source countries beside the map (Stage 64): the busiest countries, then "Other Countries" and, when there are such
     requests, "Internal or Unlocated" (no country to choose, so not a button). Each row: flag, name, count, share of the
     requests shown and a bar. A click chooses the country (again: all countries). `data` = countryRows() of pathFlow.js. -->
<script>
  import { lang, t, countryName } from '../i18n.js';
  import { num, share } from '../format.js';
  import { OTHER } from '../pathFlow.js';
  import Flag from './Flag.svelte';

  let { data, chosen = null, tone = 'accent', onselect } = $props();
  const rows = $derived([
    ...data.rows.map((r) => ({ id: r.cc, cc: r.cc, name: $countryName(r.cc), n: r.n, pick: true })),
    ...(data.other !== null ? [{ id: OTHER, name: $t('map.other'), n: data.other, pick: true }] : []),
    ...(data.unlocated !== null ? [{ id: 'none', name: $t('map.unlocated'), n: data.unlocated }] : []),
  ]);
  const max = $derived(Math.max(1, ...rows.map((r) => r.n)));
</script>

{#snippet row(r)}
  <span class="line">
    <Flag cc={r.cc} size={24} />
    <span class="name" title={r.name}>{r.name}</span>
    <b>{num(r.n, $lang)}</b>
    <span class="pc">{share(r.n, data.sum, $lang)}</span>
  </span>
  <span class="track" aria-hidden="true"><span class="bar" style="width:{r.n ? Math.max(1.5, (r.n / max) * 100) : 0}%"></span></span>
{/snippet}

<div class="countries" class:err={tone === 'err'} role="group" aria-label={$t('map.countries_aria')}>
  <span class="head"><span>{$t('map.col_country')}</span><span>{$t('col.requests')}</span></span>
  {#each rows as r (r.id)}
    {#if r.pick}
      <button type="button" class="row" class:other={chosen && chosen !== r.id} aria-pressed={chosen === r.id} onclick={() => onselect(chosen === r.id ? null : r.id)}>{@render row(r)}</button>
    {:else}
      <span class="row" class:other={!!chosen}>{@render row(r)}</span>
    {/if}
  {/each}
</div>

<style>
  .countries { display: flex; flex-direction: column; min-width: 0; --tone: var(--accent); }
  .countries.err { --tone: var(--err); }
  .head { display: flex; justify-content: space-between; align-items: center; height: 32px; padding: 0 9px; font-size: 0.8125rem; font-weight: 600; color: var(--muted); }
  .row {
    flex: 1 1 0; min-height: 52px; display: flex; flex-direction: column; justify-content: center; gap: 6px; width: 100%; padding: 6px 8px;
    border: 1px solid transparent; border-radius: 10px; background: transparent; color: var(--fg); text-align: left;
  }
  button.row { cursor: pointer; }
  button.row:hover { background: var(--nav-hover); }
  .row[aria-pressed='true'] { border-color: var(--tone); background: var(--card2); }
  .row.other { color: var(--muted); }
  .row.other :global(.flag) { opacity: 0.6; }
  .line { display: grid; grid-template-columns: 24px minmax(0, 1fr) auto 48px; gap: 10px; align-items: center; font-size: 0.875rem; line-height: 20px; }
  .name { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  b { font-weight: 600; font-variant-numeric: tabular-nums; text-align: right; }
  .pc { text-align: right; font-size: 0.8125rem; color: var(--muted); font-variant-numeric: tabular-nums; }
  .track { display: block; height: 4px; border-radius: 999px; background: var(--line); overflow: hidden; }
  .bar { display: block; height: 100%; border-radius: 999px; background: var(--tone); }
  .other .bar { opacity: 0.6; }
</style>
