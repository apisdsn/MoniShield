<!-- Incidents (docs/15-incidents.md): every alert in one place. Three filter tiles, the list and the details of the chosen one (side by side
     when there is room, else below the list), refreshed every 30 seconds while the tab is visible; #i=<id> opens one. The server sends kind +
     numbers and names, the sentences are made in incidents.js. Notes are shown as text only. -->
<script>
  import { onMount, tick, untrack } from 'svelte';
  import { lang, t } from '../i18n.js';
  import { api } from '../api.js';
  import { route, go, build } from '../state.js';
  import { num } from '../format.js';
  import { errText } from '../srv.js';
  import { SEVERITY_LEVEL, STATES, STATE_LEVEL, duration, eventText, helped, icon, links, repeated, sourceKey, text, title, when } from '../incidents.js';
  import { newIncidents } from '../lib/incidentCount.js';
  import ErrorState from '../lib/ErrorState.svelte';
  import SeverityTag from '../lib/SeverityTag.svelte';
  import Icon from '../lib/Icon.svelte';
  import { toast } from '../lib/Toast.svelte';

  let { admin = false, reloadKey = 0, onready = null } = $props();
  const REFRESH_MS = 30000;

  let filter = $state(null);   // null = open (new + acknowledged)
  let data = $state.raw(null), error = $state(null);
  let detail = $state.raw(null), detailError = $state(null);
  let sel = $state($route.incident ?? null);
  let note = $state(''), busy = $state(null), say = $state('');
  let listEl = $state(), detailEl = $state();
  let seq = 0, dseq = 0;

  async function loadList() {
    const my = ++seq;
    try {
      const j = await api.get(`/api/v1/incidents?state=${filter || 'open'}`);
      if (my !== seq) return;
      data = j; error = null;
      newIncidents.set(j.counts.new);
      if (sel === null && j.items.length) sel = j.items[0].id;
    } catch (e) { if (my === seq) error = e; }
    onready?.(true);
  }
  async function loadDetail() {
    const id = sel;
    const my = ++dseq;
    if (id === null) { detail = null; detailError = null; return; }
    try {
      const j = await api.get(`/api/v1/incidents/${id}`);
      if (my === dseq) { detail = j; detailError = null; }
    } catch (e) { if (my === dseq) { detailError = e; if (e.status === 404) { detail = null; sel = data?.items[0]?.id ?? null; } } }
  }
  const refresh = () => { loadList(); loadDetail(); };

  // (untrack: the loads read and write state, which must not run the effect again)
  $effect(() => { void [filter, reloadKey]; untrack(loadList); });
  $effect(() => { void [sel, reloadKey]; untrack(loadDetail); });
  $effect(() => { const id = $route.incident; if (id) untrack(() => { sel = id; }); });   // a link to one incident while on the page
  onMount(() => {
    const look = () => { if (!document.hidden) refresh(); };
    const id = setInterval(look, REFRESH_MS);
    document.addEventListener('visibilitychange', look);
    return () => { clearInterval(id); document.removeEventListener('visibilitychange', look); };
  });

  async function setFilter(state) {
    filter = filter === state ? null : state;
    sel = null; detail = null; note = '';
    await loadList();
  }
  async function pick(id) {
    if (id !== sel) { sel = id; note = ''; }
    go({ tab: 'incidents', incident: id }, { replace: true });
    await tick();
    // the details are under the list: bring them into view
    if (detailEl && listEl && detailEl.getBoundingClientRect().top >= listEl.getBoundingClientRect().bottom) detailEl.scrollIntoView({ block: 'start' });
  }

  async function act(action) {
    const id = sel, typed = note.trim();
    if (busy || (action === 'note' && !typed)) return;
    busy = action; say = '';
    try {
      const out = await api.post(`/api/v1/incidents/${id}/${action}`, action === 'note' ? { note: typed } : action === 'resolve' && typed ? { note: typed } : {});
      if (sel === id) { detail = out; if (action === 'note' || action === 'resolve') note = ''; }
      say = $t(`inc.done.${action}`);
      await loadList();
    } catch (e) {
      if (e.code === 'incident_state') { toast($t('inc.changed_toast')); await Promise.all([loadList(), loadDetail()]); }
      else toast($errText(e));
    } finally { busy = null; }
  }

  const items = $derived(data?.items ?? []);
  const d = $derived(detail && detail.id === sel ? detail : null);
  const facts = $derived(d ? [
    ['inc.started', when(d.opened_at, data?.now, $t, $lang)],
    ['inc.duration', duration(Date.parse(d.resolved_at || data?.now) - Date.parse(d.opened_at), $t, $lang)],
    ['inc.repeated', repeated(d, $t, $lang)],
    ['inc.handled_by', d.handler || (d.state === 'resolved' ? d.resolved_by || 'MoniShield' : $t('inc.nobody_text'))],
  ] : []);
  const out = $derived(d ? links(d, admin) : []);
  const href = (l) => l.href || build({ service: null, folder: null, module: null, ...l.to });
  const sub = (i) => [$t(sourceKey(i)), when(i.opened_at, data?.now, $t, $lang), i.handler].filter(Boolean).join(' · ');
  const listTitle = $derived(filter ? $t(`inc.state.${filter}`) : $t('inc.open_list'));
  const median = $derived(data?.median_minutes == null ? '–' : duration(data.median_minutes * 60000, $t, $lang));
</script>

<div class="top">
  <p class="muted intro">{$t('inc.intro')}</p>
  {#if data}<p class="muted med">{$t('inc.median_lead')} <b>{median}</b></p>{/if}
</div>
<p class="sr-only" aria-live="polite">{say}</p>

{#if error && !data}
  <ErrorState {error} onretry={loadList} />
{:else if !data}
  <div class="skel" aria-hidden="true">
    <div class="tiles">{#each Array(3) as _}<div class="tile blk"></div>{/each}</div>
    <div class="card blk"></div>
  </div>
  <span class="sr-only" role="status">{$t('state.loading')}</span>
{:else}
  {#if error}<ErrorState compact {error} onretry={loadList} />{/if}
  <div class="all">
    <div class="tiles" role="group" aria-label={$t('inc.filter_aria')}>
      {#each STATES as s}
        <button type="button" class="tile" aria-pressed={filter === s} onclick={() => setFilter(s)}>
          <span class="dot {s}" aria-hidden="true"></span><b>{num(data.counts[s], $lang)}</b><span class="tl">{$t(s === 'resolved' ? 'inc.tile.resolved' : `inc.state.${s}`)}</span>
        </button>
      {/each}
    </div>

    <div class="split" class:solo={!d && !items.length}>
      <section class="card list" aria-label={$t('inc.list')} bind:this={listEl}>
        <header><h2>{listTitle}</h2><span class="muted">{$t(items.length === 1 ? 'inc.count.one' : 'inc.count.many', { n: num(items.length, $lang) })}</span></header>
        {#if !items.length}
          <p class="muted none">{$t('inc.empty_text')}</p>
        {:else}
          <ul>
            {#each items as i (i.id)}
              <li>
                <button type="button" class="row" aria-pressed={sel === i.id} onclick={() => pick(i.id)}>
                  <span class="ic {i.severity}" aria-hidden="true"><Icon name={icon(i)} /></span>
                  <span class="tx"><b>{title(i, $t, $lang)}</b><span class="muted">{sub(i)}</span></span>
                  <span class="sr-only">{$t(`inc.sev.${i.severity}`)}</span>
                  <SeverityTag level={STATE_LEVEL[i.state]} text={$t(`inc.state.${i.state}`)} />
                </button>
              </li>
            {/each}
          </ul>
        {/if}
      </section>

      {#if sel !== null}
        <section class="card det" aria-label={$t('inc.details')} bind:this={detailEl}>
          {#if d}
            <div class="head">
              <span class="tags"><SeverityTag level={STATE_LEVEL[d.state]} text={$t(`inc.state.${d.state}`)} /><SeverityTag level={SEVERITY_LEVEL[d.severity]} text={$t(`inc.sev.${d.severity}`)} /></span>
              <h2>{title(d, $t, $lang)}</h2>
              <p>{text(d, $t, $lang)}</p>
            </div>
            <dl class="facts">
              {#each facts as [k, v] (k)}<div><dt class="muted">{$t(k)}</dt><dd>{v}</dd></div>{/each}
            </dl>
            <div class="acts">
              {#if d.state === 'new'}<button type="button" class="btn primary" disabled={!!busy} aria-busy={busy === 'acknowledge'} onclick={() => act('acknowledge')}>{$t('inc.acknowledge')}</button>{/if}
              {#if d.state !== 'resolved'}<button type="button" class="btn" class:primary={d.state === 'acknowledged'} disabled={!!busy} aria-busy={busy === 'resolve'} onclick={() => act('resolve')}>{$t('inc.resolve')}</button>{/if}
              {#if d.state === 'resolved'}<button type="button" class="btn" disabled={!!busy} aria-busy={busy === 'reopen'} onclick={() => act('reopen')}>{$t('inc.reopen')}</button>{/if}
              {#each out as l (l.key)}<a class="btn" href={href(l)}>{$t(l.key)}</a>{/each}
            </div>
            {#if d.last}
              <div class="helped"><b>{$t('inc.helped')}</b><span>{helped(d.last, $t, $lang)}</span></div>
            {/if}
            <div class="log">
              <h3>{$t('inc.timeline')}</h3>
              <ol>
                {#each d.events as e}
                  {@const x = eventText(e, d, $t, $lang)}
                  <li><span class="muted at">{when(e.at, data.now, $t, $lang, true)}</span><span><b>{x.who}</b> {x.what}</span></li>
                {/each}
              </ol>
            </div>
            <form class="note" onsubmit={(e) => { e.preventDefault(); act('note'); }}>
              <input type="text" aria-label={$t('inc.note_label')} placeholder={$t('inc.note_ph')} maxlength="500" bind:value={note} />
              <button type="submit" class="btn" disabled={!!busy || !note.trim()} aria-busy={busy === 'note'}>{$t('inc.add_note')}</button>
            </form>
          {:else if detailError}
            <ErrorState compact error={detailError} onretry={loadDetail} />
          {:else}
            <span class="sr-only" role="status">{$t('state.loading')}</span>
            <div class="blk wait" aria-hidden="true"></div>
          {/if}
        </section>
      {/if}
    </div>
    <p class="foot">{$t('inc.footer_note')}</p>
  </div>
{/if}

<style>
  .top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px 20px; min-height: var(--touch); margin-bottom: 14px; }
  .intro, .med { margin: 0; font-size: 0.875rem; }
  .intro { max-width: 760px; }
  .med b { color: var(--fg); font-weight: 600; font-variant-numeric: tabular-nums; }

  .all, .skel { display: flex; flex-direction: column; gap: 14px; container-type: inline-size; }
  .tiles { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
  .tile {
    display: flex; align-items: center; gap: 10px; min-height: 56px; min-width: 0; padding: 6px 16px; text-align: left; font: inherit; color: var(--fg); cursor: pointer;
    background: var(--card-bg); border: 1px solid var(--card-border); border-radius: 14px; box-shadow: var(--glow);
  }
  .tile:hover { background: var(--row-hover); }
  .tile[aria-pressed='true'] { background: var(--seg-on); border-color: var(--accent); }
  .tile b { font-size: 1.25rem; line-height: 1.75rem; font-weight: 600; font-variant-numeric: tabular-nums; }
  .tile .tl { font-size: 0.875rem; }
  .dot { margin: 0; width: 8px; height: 8px; }
  .dot.new { background: var(--err); }
  .dot.acknowledged { background: var(--warn); }
  .dot.resolved { background: var(--accent); }

  .split { display: grid; grid-template-columns: minmax(0, 1fr); gap: 14px; align-items: start; }
  @container (min-width: 760px) { .split:not(.solo) { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  .list { padding: 0; overflow: hidden; container-type: inline-size; }
  .list > header { display: flex; align-items: center; justify-content: space-between; flex-wrap: nowrap; gap: 12px; min-height: 56px; margin: 0; padding: 8px 20px; border-bottom: 1px solid var(--line); }
  .list h2, .log h3 { text-transform: none; }
  .list header .muted { font-size: 0.8125rem; font-variant-numeric: tabular-nums; }
  .none { margin: 0; padding: 24px 20px; }
  ul, ol { list-style: none; margin: 0; padding: 0; }
  .row {
    display: flex; align-items: center; gap: 12px; width: 100%; min-height: 72px; padding: 12px 20px; text-align: left; font: inherit; color: var(--fg);
    background: transparent; border: 0; border-bottom: 1px solid var(--line); cursor: pointer;
  }
  li:last-child > .row { border-bottom: 0; }
  .row:hover { background: var(--row-hover); }
  .row[aria-pressed='true'] { background: var(--seg-on); }
  .row:focus-visible { outline-offset: -2px; }
  .ic { flex: none; width: 36px; height: 36px; display: grid; place-items: center; border-radius: 10px; border: 1px solid; }
  .ic.critical { color: var(--sev3-fg); background: color-mix(in srgb, var(--err) 12%, transparent); border-color: color-mix(in srgb, var(--err) 35%, transparent); }
  .ic.warning { color: var(--sev2-fg); background: color-mix(in srgb, var(--warn) 12%, transparent); border-color: color-mix(in srgb, var(--warn) 35%, transparent); }
  .tx { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 2px; overflow-wrap: anywhere; }
  /* very narrow: the state goes under the text, so the title keeps its width */
  @container (max-width: 330px) {
    .row { flex-wrap: wrap; row-gap: 8px; }
    .tx { flex-basis: calc(100% - 48px); }
    .row > :global(.tag) { margin-left: 48px; }
  }
  .tx b { font-size: 0.875rem; line-height: 1.25rem; font-weight: 600; }
  .tx .muted { font-size: 0.8125rem; line-height: 1.25rem; font-variant-numeric: tabular-nums; }

  .det { display: flex; flex-direction: column; gap: 18px; scroll-margin-top: 132px; container-type: inline-size; }
  .head { display: flex; flex-direction: column; gap: 10px; overflow-wrap: anywhere; }
  .tags { display: flex; flex-wrap: wrap; gap: 8px; }
  .head h2 { font-size: 1.125rem; line-height: 1.625rem; font-weight: 600; text-transform: none; }
  .head p { margin: 0; line-height: 1.375rem; color: var(--nav-fg); }
  .facts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 0; padding: 14px 0; border-block: 1px solid var(--line); }
  @container (min-width: 460px) { .facts { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
  .facts div { display: flex; flex-direction: column; gap: 2px; min-width: 0; overflow-wrap: anywhere; }
  .facts dt { font-size: 0.75rem; line-height: 1rem; }
  .facts dd { margin: 0; font-weight: 600; line-height: 1.25rem; font-variant-numeric: tabular-nums; }
  .acts { display: flex; flex-wrap: wrap; gap: 10px; }
  .acts .btn, .note .btn { min-height: var(--touch); white-space: nowrap; }
  .helped { display: flex; flex-direction: column; gap: 2px; padding: 14px 16px; background: var(--bg); border: 1px solid var(--line); border-radius: var(--r-box); overflow-wrap: anywhere; }
  .helped b { font-weight: 600; }
  .helped span { color: var(--nav-fg); }
  .log h3 { font-size: 0.875rem; font-weight: 600; margin: 0 0 10px; }
  .log li { display: grid; grid-template-columns: 92px minmax(0, 1fr); gap: 14px; padding: 10px 0; border-top: 1px solid var(--line); line-height: 1.25rem; overflow-wrap: anywhere; }
  .log li b { font-weight: 600; }
  .at { font-variant-numeric: tabular-nums; }
  .note { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 10px; }
  .note input { min-height: var(--touch); min-width: 0; width: 100%; }
  @container (max-width: 420px) { .note { grid-template-columns: minmax(0, 1fr); } }
  .foot { margin: 0; padding: 14px 18px; border: 1px dashed var(--line-strong); border-radius: 14px; line-height: 1.3125rem; color: var(--nav-fg); }

  .blk { background: var(--card); box-shadow: none; }
  .skel .card.blk { height: 420px; }
  .skel .tile { cursor: default; }
  .wait { height: 360px; border-radius: var(--r-box); }

  @container (max-width: 640px) { .tiles { grid-template-columns: minmax(0, 1fr); } }
</style>
