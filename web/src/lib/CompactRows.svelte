<!-- Rows of a compact table (stage 68, Security page). Desktop: fixed column widths, one row height, the body scrolls under a
     sticky header. ≤ 560 px: each row is a list of "label: value" lines. A cell shows ONE value; column.cell(row) ->
     {main, sub?, tone?, mono?, tag? (severity level), ip? (address for the IP profile link), more? (number behind "+N"),
     tab? (dialog tab), open? (main text opens the dialog), alert? (warning text), wrap? (wraps on phones), title?}.
     All data text is rendered as text. Sorting and data stay in DataTable.svelte. -->
<script>
  import { lang, t } from '../i18n.js';
  import { num } from '../format.js';
  import { route, build } from '../state.js';
  import Icon from './Icon.svelte';
  import SeverityTag from './SeverityTag.svelte';

  let { title, columns, rows, sort = null, dir = 'desc', busy = false, empty, onsort, onopen } = $props();
</script>

{#snippet value(x, row)}
  {#if x.ip}
    <a class="m mono ip" class:long={x.ip.length > 15} href={build({ tab: 'ip', service: x.ip, folder: $route.folder })} title={$t('ipp.open', { ip: x.ip })}>{x.ip}</a>
  {:else if x.open}
    <button class="m link" class:mono={x.mono} class:wrap={x.wrap} title={x.title ?? x.main} onclick={() => onopen(row, x.tab)}><span>{x.main}</span></button>
  {:else if x.tag}
    <span class="m" title={x.title ?? x.main}><SeverityTag level={x.tag} text={x.main} /></span>
  {:else}
    <span class={['m', x.tone]} class:mono={x.mono} class:wrap={x.wrap} title={x.title ?? x.main}>{x.main}</span>
  {/if}
  {#if x.alert}<span class="al" title={x.alert}><Icon name="alert" size={13} /><span class="said">{x.alert}</span></span>{/if}
  {#if x.sub}<span class="s" title={x.sub}>{#if x.own}<span class="own">{x.own}</span> · {/if}{x.sub}</span>{/if}
{/snippet}

<div class="scroll ct" class:busy aria-busy={busy}>
  <table>
    <caption class="sr-only">{title}</caption>
    <thead>
      <tr>
        {#each columns as c}
          <th scope="col" class:n={c.type === 'num'} style="width:{c.w}%" aria-sort={sort === c.key ? (dir === 'asc' ? 'ascending' : 'descending') : c.sort ? 'none' : undefined}>
            {#if c.sort}<button class="sort" onclick={() => onsort(c)}>{c.label}{#if sort === c.key}<span class="arrow"><Icon name={dir === 'asc' ? 'up' : 'down'} size={12} /></span>{/if}</button>{:else}{c.label}{/if}
          </th>
        {/each}
      </tr>
    </thead>
    <tbody>
      {#each rows as row}
        <tr>
          {#each columns as c}
            {@const x = c.cell(row)}
            <td class:n={c.type === 'num'} data-label={c.label}>
              {#if x.more > 0}
                <div class="w"><div class="v">{@render value(x, row)}</div>
                  <button class="more" onclick={() => onopen(row, x.tab)} aria-label={x.moreLabel} title={x.moreLabel}><span>+{num(x.more, $lang)}</span></button></div>
              {:else if x.sub || x.alert}
                <div class="v">{@render value(x, row)}</div>
              {:else}
                {@render value(x, row)}
              {/if}
            </td>
          {/each}
        </tr>
      {:else}
        <tr><td class="none" colspan={columns.length}>{empty}</td></tr>
      {/each}
    </tbody>
  </table>
</div>

<style>
  .ct { max-height: 488px; border-top: 1px solid var(--line); transition: opacity 0.15s; }   /* header + 7 rows */
  .ct.busy { opacity: 0.6; }
  table { width: 100%; min-width: 980px; table-layout: fixed; border-collapse: collapse; font-size: 0.875rem; }
  th, td { text-align: left; padding: 0 12px; vertical-align: middle; border-bottom: 1px solid var(--row-line); }
  th:first-child, td:first-child { padding-left: 20px; }
  th:last-child, td:last-child { padding-right: 20px; }
  th {
    height: 40px; position: sticky; top: 0; z-index: 2; background: var(--th-bg); box-shadow: inset 0 -1px 0 var(--line);
    color: var(--th-fg); font-weight: 600; font-size: 0.75rem; line-height: 1.25;
  }
  td { height: 64px; line-height: 20px; }
  .n { text-align: right; font-variant-numeric: tabular-nums; }
  tbody tr:hover td { background: var(--row-hover); }
  .sort { all: unset; cursor: pointer; display: inline-flex; align-items: center; min-height: 39px; position: relative; }
  .sort:focus-visible { outline: 2px solid var(--focus); outline-offset: -2px; }
  .arrow { display: inline-flex; margin-left: 3px; }
  .n .arrow { position: absolute; right: 100%; margin: 0 2px 0 0; }   /* the number column keeps its right edge */
  .w { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .w .v, .w .m { min-width: 0; }
  .w .v { flex: 1 1 0; }
  .m, .s { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .m.mono { font-size: 0.75rem; }
  .s { font-size: 0.75rem; line-height: 18px; color: var(--muted); }
  .own { color: var(--sevok-fg); font-weight: 600; }
  .muted { color: var(--muted); }
  .strong, .WARN, .ERROR, .s2, .s3, .s4, .s5 { font-weight: 600; }
  .al { display: flex; align-items: center; gap: 4px; height: 18px; font-size: 0.75rem; color: var(--warn); }   /* a second line: the icon, on phones with the words */
  .said { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
  .link > span { display: block; overflow: hidden; text-overflow: ellipsis; }
  .link { width: 100%; padding: 0; border: 0; background: transparent; text-align: left; cursor: pointer; }
  .link:hover { color: var(--accent-text); }
  .ip { position: relative; color: inherit; font-weight: 600; font-variant-numeric: tabular-nums; text-decoration: none; }
  .ip:hover, .ip:focus-visible { color: var(--accent-text); text-decoration: underline; }
  .ip.long { white-space: normal; overflow-wrap: anywhere; font-size: 0.6875rem; line-height: 14px; }   /* IPv6: wraps, never cut */
  .link:focus-visible, .ip:focus-visible { outline-offset: -2px; }
  .m :global(.tag) { display: inline-block; max-width: 100%; overflow: hidden; text-overflow: ellipsis; vertical-align: top; line-height: 20px; }
  .m :global(.tag)::before { display: inline-block; margin-right: 6px; vertical-align: middle; }
  .more { flex: none; min-width: 44px; margin-left: -6px; height: 44px; padding: 0; border: 0; background: transparent; color: var(--accent-text); cursor: pointer; display: inline-flex; align-items: center; justify-content: flex-end; }
  .more span { min-width: 36px; height: 24px; padding: 0 7px; display: inline-flex; align-items: center; justify-content: center; border: 1px solid var(--line-strong); border-radius: 12px; background: var(--card); font-size: 0.75rem; font-weight: 600; font-variant-numeric: tabular-nums; }
  .more:hover span { background: var(--ctl-hover); }
  td.none { color: var(--muted); }

  /* a narrower card (the container is .card.dense in DataTable.svelte): less space between columns */
  @container (max-width: 1140px) {
    th, td { padding: 0 7px; }
    th:first-child, td:first-child { padding-left: 14px; }
    th:last-child, td:last-child { padding-right: 14px; }
    .w { gap: 6px; }
    .m.mono.ip:not(.long) { font-size: 0.71875rem; }
  }
  /* 561–900 px: the table scrolls inside the card, the first column stays */
  @media (min-width: 561px) and (max-width: 900px) {
    th:first-child, td:first-child { position: sticky; left: 0; background: var(--card); z-index: 1; }
    th:first-child { z-index: 3; background: var(--th-bg); }
  }
  @media (max-width: 900px), (pointer: coarse) {
    .link, .ip:not(.long) { padding-block: 12px; margin-block: -12px; }   /* 44 px hit area without a taller row */
    .sort { min-width: var(--touch); }
    .n .sort { justify-content: flex-end; }
  }
  @media (max-width: 560px) {
    .ct { max-height: none; overflow: visible; }
    table, tbody, tr, td { display: block; }
    table { min-width: 0; }
    thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
    tbody { padding: 0 16px; }
    tr { padding: 10px 0; border-bottom: 1px solid var(--line); }
    td, td:first-child, td:last-child { display: grid; grid-template-columns: max-content minmax(0, 1fr); align-items: center; gap: 12px; height: auto; min-height: 48px; padding: 4px 0; border: 0; text-align: right; }
    td::before { content: attr(data-label); text-align: left; color: var(--muted); font-size: 0.8125rem; }
    td.none { display: block; text-align: left; padding: 20px 0; }
    td.none::before { content: none; }
    tbody tr:hover td { background: none; }
    .w { justify-content: flex-end; gap: 8px; }
    .more { margin-left: 0; }
    .link { text-align: right; }
    .al { justify-content: flex-end; }
    .said { position: static; width: auto; height: auto; clip: auto; }
    .m.wrap { white-space: normal; overflow-wrap: anywhere; }   /* four lines, the rest in the title and the dialog */
    span.m.wrap, .link.wrap > span { display: -webkit-box; -webkit-line-clamp: 4; line-clamp: 4; -webkit-box-orient: vertical; }
  }
</style>
