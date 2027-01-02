<!-- Services index (/services, stage 71): the services of the chosen day with their numbers from the folder summary
     (GET /api/v1/folders/{folder}); each row opens the service. Statuses and details come in later stages. A filter when
     there are more than 8. Wide screen: a table; phone: rows with name, lines and errors. -->
<script>
  import { lang, t } from '../i18n.js';
  import { num, sysName } from '../format.js';
  import { build, route } from '../state.js';
  import EmptyState from '../lib/EmptyState.svelte';
  import Skeleton from '../lib/Skeleton.svelte';
  import Icon from '../lib/Icon.svelte';

  let { folder, summary = null } = $props();
  const current = $derived(summary?.folder === folder ? summary : null);
  let q = $state('');
  const all = $derived(current?.services || []);
  const list = $derived(all.filter((s) => sysName(s.service).toLowerCase().includes(q.trim().toLowerCase())));
  const href = (service) => build({ ...$route, tab: 'service', service, folder, q: null });
  const word = (key, n) => `${num(n, $lang)} ${$t(n === 1 ? `status.${key}_one` : `status.${key}`)}`;
</script>

{#if !current}
  <Skeleton kpis={0} charts={0} />
{:else if !all.length}
  <EmptyState title={$t('services.empty')} />
{:else}
  <div class="svc">
    {#if all.length > 8}
      <div class="find">
        <label class="sr-only" for="svc-q">{$t('services.filter')}</label>
        <input id="svc-q" type="search" data-filter placeholder={$t('table.filter')} bind:value={q} autocomplete="off" spellcheck="false" />
      </div>
    {/if}
    <div class="tbl" role="table" aria-label={$t('nav.services')}>
      <div class="r h" role="row">
        <span role="columnheader">{$t('col.service')}</span>
        <span role="columnheader" class="n">{$t('services.lines')}</span>
        <span role="columnheader" class="n">{$t('kpi.error')}</span>
        <span role="columnheader" class="n">{$t('services.warnings')}</span>
        <span role="columnheader" class="n">{$t('services.requests')}</span>
        <span role="columnheader" class="n">{$t('services.n5xx')}</span>
      </div>
      {#each list as s (s.service)}
        <div class="r" role="row">
          <span role="cell" class="name">
            <a class="sys" href={href(s.service)}>{sysName(s.service)}</a>
            {#if s.files_corrupt}<span class="bad">{$t('ov.badge_corrupt')}</span>{/if}
            <span class="short" aria-hidden="true">{word('lines', s.lines)}, <span class:err={s.err > 0}>{word('errors', s.err)}</span></span>
          </span>
          <span role="cell" class="n">{num(s.lines, $lang)}</span>
          <span role="cell" class="n" class:err={s.err > 0}>{num(s.err, $lang)}</span>
          <span role="cell" class="n">{num(s.warn, $lang)}</span>
          <span role="cell" class="n">{#if s.requests}{num(s.requests, $lang)}{:else}<span class="muted">–</span>{/if}</span>
          <span role="cell" class="n">{#if s.requests}{num(s.n5xx, $lang)}{:else}<span class="muted">–</span>{/if}</span>
          <span class="go" aria-hidden="true"><Icon name="next" size={17} /></span>
        </div>
      {:else}
        <p class="none muted">{$t('table.no_match', { q: q.trim() })}</p>
      {/each}
    </div>
    <p class="note muted">{$t('services.note')}</p>
  </div>
{/if}

<style>
  /* the rows run to the edges of the sheet */
  .svc { margin: 0 calc(-1 * var(--pad)); border-top: 1px solid var(--line); }
  .find { display: flex; justify-content: flex-end; padding: 10px var(--pad); border-bottom: 1px solid var(--line); }
  .find input { width: 260px; max-width: 100%; min-height: var(--touch); }
  .r { position: relative; display: grid; grid-template-columns: minmax(0, 2fr) repeat(5, minmax(0, 1fr)); gap: 16px; align-items: center; min-height: 49px; padding: 0 var(--pad); border-bottom: 1px solid var(--line); font-size: 0.875rem; }
  .r:not(.h):hover { background: var(--row-hover); }
  .h { min-height: 43px; font-size: 0.8125rem; color: var(--muted); }
  .n { text-align: right; font-variant-numeric: tabular-nums; }
  .err { color: var(--err); }
  .name { min-width: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 0 10px; }
  .name a { color: var(--fg); font-weight: 600; text-decoration: none; overflow-wrap: anywhere; }
  .name a::after { content: ''; position: absolute; inset: 0; }   /* the whole row opens the service */
  .bad { font-size: 0.75rem; font-weight: 600; color: var(--warn); }
  .short, .go { display: none; }
  .none, .note { margin: 0; padding: 14px var(--pad); }
  .note { font-size: 0.8125rem; }
  @media (max-width: 900px) {
    .find { padding-block: 10px; }
    .find input { width: 100%; }
    .h, .r > .n { display: none; }
    .r { grid-template-columns: minmax(0, 1fr) auto; min-height: 64px; padding: 10px var(--pad); }
    .name { flex-direction: column; align-items: flex-start; }
    .note { display: none; }   /* no dashes on a phone */
    .short { display: block; color: var(--muted); font-size: 0.8125rem; font-variant-numeric: tabular-nums; }
    .go { display: block; color: var(--muted); }
  }
</style>
