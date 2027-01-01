<!-- Details of one table row (stage 68): the values behind "+N". model (null = closed) =
     {title, sub, facts: [{label, value, mono?, warn?}], tab, tabs: [{id, label, count, items}]},
     item = {a, b?, n?, ip?, tag? (severity level), mono?, tone?, note? (not an entry of the list), copy? (line for "Copy All")}.
     At most 100 entries are drawn at a time. All data text is rendered as text. -->
<script>
  import { untrack } from 'svelte';
  import { lang, t } from '../i18n.js';
  import { num } from '../format.js';
  import { route, build } from '../state.js';
  import Dialog from './Dialog.svelte';
  import Icon from './Icon.svelte';
  import SeverityTag from './SeverityTag.svelte';

  let { model = $bindable(null) } = $props();
  const STEP = 100;
  let open = $state(false), tab = $state(null), q = $state(''), limit = $state(STEP), copied = $state(false);
  let group = $state(), timer;

  $effect(() => {   // data-autofocus: Dialog.svelte focuses the open tab, not the first one
    const m = model;
    if (m) untrack(() => { pick(m.tab); open = true; });
  });
  function pick(id) { tab = id; q = ''; limit = STEP; copied = false; }

  const cur = $derived(model?.tabs.find((x) => x.id === tab) || model?.tabs[0]);
  const items = $derived.by(() => {
    const needle = q.trim().toLowerCase();
    return !cur ? [] : needle ? cur.items.filter((x) => `${x.a} ${x.b || ''}`.toLowerCase().includes(needle)) : cur.items;
  });

  function keys(e) {   // radio group: arrows move and choose
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const n = model.tabs.length, i = (model.tabs.indexOf(cur) + step + n) % n;
    pick(model.tabs[i].id);
    group.children[i].focus();
  }
  async function copyAll() {
    try {
      await navigator.clipboard.writeText(cur.items.filter((x) => !x.note).map((x) => x.copy ?? x.a).join('\n'));
      copied = true; clearTimeout(timer); timer = setTimeout(() => (copied = false), 1500);
    } catch { /* clipboard refused: nothing changes */ }
  }
  const count = (n) => $t(n === 1 ? 'dlg.entry' : 'dlg.entries', { n: num(n, $lang) });
</script>

<Dialog bind:open title={model?.title ?? ''} subtitle={model?.sub} onclose={() => (model = null)}>
  {#if model && cur}
    <div class="rd">
      {#if model.facts.length}
        <dl>
          {#each model.facts as f}<div><dt>{f.label}</dt><dd class:mono={f.mono} class:warn={f.warn}>{f.value}</dd></div>{/each}
        </dl>
      {/if}
      <div class="tabs" role="radiogroup" tabindex="-1" aria-label={$t('dlg.details')} bind:this={group} onkeydown={keys}>
        {#each model.tabs as x (x.id)}
          <button type="button" class="btn" role="radio" aria-checked={x === cur} tabindex={x === cur ? 0 : -1} data-autofocus={x === cur ? '' : undefined} onclick={() => pick(x.id)}>{x.label} ({num(x.count, $lang)})</button>
        {/each}
      </div>
      {#if cur.items.length > 10}
        <label class="find"><Icon name="search" size={16} /><input type="search" placeholder={$t('table.filter')} aria-label={$t('dlg.filter')} bind:value={q} oninput={() => (limit = STEP)} autocomplete="off" spellcheck="false" /></label>
      {/if}
      <!-- svelte-ignore a11y_no_noninteractive_tabindex (a scrolling list must be reachable with the keyboard) -->
      <div class="list scroll" tabindex="0" role="region" aria-label={cur.label}>
        {#key cur.id}
          <ul>
            {#each items.slice(0, limit) as x}
              <li>
                <span class="a">
                  {#if x.ip}<a class="mono ip" href={build({ tab: 'ip', service: x.ip, folder: $route.folder })} title={$t('ipp.open', { ip: x.ip })} onclick={() => (open = false)}>{x.ip}</a>
                  {:else if x.tag}<span><SeverityTag level={x.tag} text={x.a} /></span>
                  {:else}<span class={x.tone} class:mono={x.mono}>{x.a}</span>{/if}
                  {#if x.b}<span class="b">{x.b}</span>{/if}
                </span>
                {#if x.n !== undefined}<span class="num">{num(x.n, $lang)}</span>{/if}
              </li>
            {:else}
              <li class="b">{q ? $t('table.no_match', { q }) : $t('table.no_data')}</li>
            {/each}
          </ul>
          {#if items.length > limit}<button type="button" class="btn next" onclick={() => (limit += STEP)}>{$t('table.more', { n: num(Math.min(STEP, items.length - limit), $lang) })}</button>{/if}
        {/key}
      </div>
    </div>
  {/if}
  {#snippet footer()}
    <span class="total muted num">{!cur ? '' : q ? $t('table.showing', { n: num(items.length, $lang), m: num(cur.items.length, $lang) }) : count(cur.count)}</span>
    <button type="button" class="btn" onclick={copyAll} aria-live="polite">{$t(copied ? 'dlg.copied' : 'dlg.copy_all')}</button>
    <button type="button" class="btn primary" onclick={() => (open = false)}>{$t('action.close')}</button>
  {/snippet}
</Dialog>

<style>
  .rd { display: flex; flex-direction: column; gap: 12px; }
  dl { margin: 0; }
  dl > div { display: grid; grid-template-columns: 120px minmax(0, 1fr); gap: 16px; padding: 8px 0; border-bottom: 1px solid var(--row-line); }
  dt { color: var(--muted); }
  dd { margin: 0; overflow-wrap: anywhere; white-space: pre-line; }
  dd.warn { color: var(--warn); font-weight: 600; }
  .tabs { display: flex; flex-wrap: wrap; gap: 8px; }
  .tabs .btn { min-height: var(--touch); }
  .tabs .btn[aria-checked='true'] { background: var(--seg-on); border-color: var(--accent); color: var(--accent-text); font-weight: 600; }
  .find { position: relative; display: flex; align-items: center; color: var(--muted); }
  .find :global(svg) { position: absolute; left: 13px; pointer-events: none; }
  .find input { width: 100%; padding-left: 38px; color: var(--fg); }
  .list { height: 280px; flex: none; overflow-x: hidden; border: 1px solid var(--line); border-radius: var(--r-box); }
  ul { list-style: none; margin: 0; padding: 0; }
  li { display: flex; align-items: center; justify-content: space-between; gap: 16px; min-height: 56px; padding: 8px 16px; border-bottom: 1px solid var(--row-line); }
  .a { display: flex; flex-direction: column; align-items: flex-start; min-width: 0; overflow-wrap: anywhere; }
  .b { font-size: 0.75rem; line-height: 18px; color: var(--muted); }
  .ip { color: inherit; font-weight: 600; font-size: 0.8125rem; text-decoration: none; display: inline-flex; align-items: center; min-height: 24px; }
  .ip:hover, .ip:focus-visible { color: var(--accent-text); text-decoration: underline; }
  .s2, .s3, .s4, .s5 { font-weight: 600; }
  .next { display: flex; margin: 10px auto; }
  .total { margin-right: auto; align-self: center; }
  @media (max-width: 900px), (pointer: coarse) { .ip { min-height: var(--touch); margin-block: -8px; } }
</style>
